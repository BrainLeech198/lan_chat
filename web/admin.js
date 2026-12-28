document.querySelector('#current-port').textContent = location.port || (location.protocol === 'https:' ? '443' : '80');
const rowsEl = document.querySelector('#rows');
const searchInput = document.querySelector('#search');
const statusEl = document.querySelector('#status');
const loadOlderButton = document.querySelector('#load-older');
let oldestId = null;
let debounceTimer = null;

function formatBytes(size) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  if (size < 1024 * 1024 * 1024) return `${(size / (1024 * 1024)).toFixed(1)} MB`;
  return `${(size / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}
function formatTime(value) { return value ? new Date(value).toLocaleString() : '—'; }
function cell(row, value, className = '') {
  const item = document.createElement('td');
  if (className) item.className = className;
  item.textContent = value ?? '';
  row.append(item);
  return item;
}
function button(label, action, danger = false) {
  const item = document.createElement('button');
  item.className = `button small-button${danger ? ' danger' : ''}`;
  item.textContent = label;
  item.addEventListener('click', action);
  return item;
}
async function api(url, options = {}) {
  const response = await fetch(url, { ...options, headers: { ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers } });
  const result = response.status === 204 ? {} : await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.detail || `请求失败 (${response.status})`);
  return result;
}
function inlineMessage(element, text, error = false) {
  element.replaceChildren();
  element.textContent = text;
  element.style.color = error ? '#bd3434' : '';
}

document.querySelectorAll('.tab').forEach((tab) => tab.addEventListener('click', () => {
  document.querySelectorAll('.tab, .panel').forEach((item) => item.classList.remove('active'));
  tab.classList.add('active');
  document.querySelector(`#${tab.dataset.panel}`).classList.add('active');
  if (tab.dataset.panel === 'members') loadUsers();
  if (tab.dataset.panel === 'files') loadFiles();
  if (tab.dataset.panel === 'overview') loadOverview();
}));

async function loadOverview() {
  const stats = await api('/api/admin/overview');
  const values = [['在线成员', stats.online], ['历史身份', stats.users], ['聊天消息', stats.messages], ['附件记录', stats.files], ['数据库记录附件大小', formatBytes(stats.attachment_bytes)], ['上传目录实际占用', formatBytes(stats.upload_directory_bytes)], ['孤儿附件', stats.orphan_files], ['数据库文件', formatBytes(stats.database_bytes)]];
  const container = document.querySelector('#stats');
  container.replaceChildren();
  for (const [label, value] of values) {
    const card = document.createElement('div'); card.className = 'stat';
    const strong = document.createElement('strong'); strong.textContent = value;
    const span = document.createElement('span'); span.textContent = label;
    card.append(strong, span); container.append(card);
  }
}

const memberSearch = document.querySelector('#member-search');
async function loadUsers() {
  const members = await api(`/api/admin/users?q=${encodeURIComponent(memberSearch.value.trim())}`);
  const body = document.querySelector('#member-rows'); body.replaceChildren();
  for (const member of members) {
    const row = document.createElement('tr');
    const identity = cell(row, `${member.name}\n${member.id}`); identity.style.whiteSpace = 'pre-line';
    cell(row, member.online ? '在线' : '离线'); cell(row, String(member.message_count)); cell(row, formatTime(member.last_message_at));
    const actions = document.createElement('td');
    actions.append(button('改名', async () => {
      const input = document.createElement('input'); input.className = 'inline-input'; input.value = member.name; input.maxLength = 20; input.setAttribute('aria-label', `为 ${member.name} 设置新昵称`);
      const save = button('保存', async () => {
        try { await api(`/api/admin/users/${encodeURIComponent(member.id)}`, { method: 'PATCH', body: JSON.stringify({ nickname: input.value.trim() }) }); await loadUsers(); }
        catch (error) { inlineMessage(document.querySelector('#member-message'), error.message, true); }
      });
      actions.replaceChildren(input, save); input.focus();
    }));
    actions.append(button('撤销身份', async () => {
      const confirmation = document.createElement('div'); confirmation.className = 'confirm-inline';
      const text = document.createElement('span'); text.textContent = `撤销 ${member.name}？将断开在线连接，但保留历史消息。`;
      const error = document.createElement('span'); error.className = 'muted';
      confirmation.append(text, button('确认撤销', async () => {
        try { await api(`/api/admin/users/${encodeURIComponent(member.id)}`, { method: 'DELETE' }); await loadUsers(); }
        catch (failure) { inlineMessage(error, failure.message, true); }
      }, true), button('取消', () => confirmation.remove()), error);
      actions.replaceChildren(confirmation);
    }, true));
    row.append(actions); body.append(row);
  }
}
document.querySelector('#refresh-members').addEventListener('click', () => loadUsers().catch((error) => inlineMessage(document.querySelector('#member-message'), error.message, true)));
memberSearch.addEventListener('input', () => { clearTimeout(debounceTimer); debounceTimer = setTimeout(() => loadUsers().catch(() => {}), 250); });

const fileSearch = document.querySelector('#file-search');
async function loadFiles() {
  const files = await api(`/api/admin/files?q=${encodeURIComponent(fileSearch.value.trim())}`);
  const body = document.querySelector('#file-rows'); body.replaceChildren();
  for (const file of files) {
    const row = document.createElement('tr'); cell(row, file.file_name || file.file_id); cell(row, file.sender_name); cell(row, formatBytes(file.file_size || 0)); cell(row, String(file.message_count)); cell(row, formatTime(file.created_at));
    const actions = document.createElement('td');
    actions.append(button('删除附件及相关消息', async () => {
      const confirm = document.createElement('div'); confirm.className = 'confirm-inline';
      const text = document.createElement('span'); text.textContent = `将删除“${file.file_name || file.file_id}”及 ${file.message_count} 条引用消息。`;
    const error = document.createElement('span'); error.className = 'muted';
    confirm.append(text, button('确认删除', async () => { try { await api(`/api/admin/files/${encodeURIComponent(file.file_id)}`, { method: 'DELETE' }); await loadFiles(); await loadOverview(); } catch (failure) { inlineMessage(error, failure.message, true); } }, true), button('取消', () => confirm.remove()), error); actions.replaceChildren(confirm);
    }, true)); row.append(actions); body.append(row);
  }
}
document.querySelector('#refresh-files').addEventListener('click', () => loadFiles().catch(() => {}));
fileSearch.addEventListener('input', () => { clearTimeout(debounceTimer); debounceTimer = setTimeout(() => loadFiles().catch(() => {}), 250); });
document.querySelector('#clean-orphans').addEventListener('click', () => {
  const result = document.querySelector('#cleanup-result');
  const confirm = document.createElement('span'); confirm.textContent = '只删除磁盘上未被消息引用的应用附件文件。';
  const error = document.createElement('span'); error.className = 'muted';
  const yes = button('确认清理', async () => { try { const data = await api('/api/admin/orphan-files', { method: 'DELETE' }); inlineMessage(result, `已清理 ${data.deleted_files} 个孤儿附件。`); await loadOverview(); } catch (failure) { inlineMessage(error, failure.message, true); } confirm.remove(); }, true);
  const no = button('取消', () => confirm.remove()); confirm.append(yes, no, error); result.replaceChildren(confirm);
});

function updateSelectionState() { document.querySelector('#delete-selected').disabled = selectedIds().length === 0; }
function selectedIds() { return Array.from(document.querySelectorAll('.row-select:checked')).map((input) => Number(input.closest('tr').dataset.messageId)); }
function renderMessage(message, prepend = false) {
  const row = document.createElement('tr'); row.dataset.messageId = message.id;
  const checkCell = document.createElement('td'); checkCell.className = 'check-col';
  const checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.className = 'row-select'; checkbox.setAttribute('aria-label', `选择消息 ${message.id}`); checkbox.addEventListener('change', updateSelectionState); checkCell.append(checkbox); row.append(checkCell);
  cell(row, formatTime(message.created_at), 'time-cell'); cell(row, message.sender_name);
  const content = document.createElement('td');
  const addText = (text, className) => { if (!text) return; const el = document.createElement('div'); el.className = className; el.textContent = text; content.append(el); };
  addText(message.text || (message.image_url ? '[图片]' : ''), 'content-text');
  if (message.file_name) addText(`${message.file_name} · ${formatBytes(message.file_size || 0)}`, 'content-attachment');
  if (message.reply_to_id) addText(`回复 ${message.reply_to_name || '成员'}：${message.reply_to_text || ''}`, 'content-reply');
  row.append(content); prepend ? rowsEl.prepend(row) : rowsEl.append(row);
}
async function loadHistory(older = false) {
  const params = new URLSearchParams({ q: searchInput.value.trim(), limit: '200' }); if (older && oldestId) params.set('before_id', String(oldestId));
  statusEl.textContent = '正在读取…';
  const messages = await api(`/api/admin/messages?${params}`);
  if (!older) { rowsEl.replaceChildren(); oldestId = null; }
  for (const message of (older ? [...messages].reverse() : messages)) renderMessage(message, older);
  if (messages.length) oldestId = messages[0].id;
  loadOlderButton.hidden = messages.length < 200; statusEl.textContent = `当前列表 ${rowsEl.children.length} 条记录`; updateSelectionState();
}
document.querySelector('#select-visible').addEventListener('click', () => { document.querySelectorAll('.row-select').forEach((item) => { item.checked = true; }); updateSelectionState(); });
document.querySelector('#delete-selected').addEventListener('click', () => {
  const ids = selectedIds(); const confirm = document.createElement('div'); confirm.className = 'confirm-inline';
  const text = document.createElement('span'); text.textContent = `删除选中的 ${ids.length} 条消息及其附件？`;
  confirm.append(text, button('确认删除', async () => { try { for (let offset = 0; offset < ids.length; offset += 400) await api('/api/admin/messages', { method: 'DELETE', body: JSON.stringify({ ids: ids.slice(offset, offset + 400) }) }); await loadHistory(); await loadOverview(); } catch (error) { inlineMessage(statusEl, error.message, true); } confirm.remove(); }, true), button('取消', () => confirm.remove())); statusEl.replaceChildren(confirm);
});
document.querySelector('#clear-history').addEventListener('click', () => {
  const confirm = document.createElement('div'); confirm.className = 'confirm-inline'; const text = document.createElement('span'); text.textContent = '清空所有聊天消息及其附件，此操作不能撤销。';
  confirm.append(text, button('确认清空', async () => { try { await api('/api/admin/messages', { method: 'DELETE', body: JSON.stringify({ all: true }) }); await loadHistory(); await loadOverview(); } catch (error) { inlineMessage(statusEl, error.message, true); } confirm.remove(); }, true), button('取消', () => confirm.remove())); statusEl.replaceChildren(confirm);
});
searchInput.addEventListener('input', () => { clearTimeout(debounceTimer); debounceTimer = setTimeout(() => loadHistory().catch((error) => inlineMessage(statusEl, error.message, true)), 250); });
loadOlderButton.addEventListener('click', () => loadHistory(true).catch((error) => inlineMessage(statusEl, error.message, true)));
loadOverview().catch(() => {});
loadHistory().catch((error) => inlineMessage(statusEl, error.message, true));
