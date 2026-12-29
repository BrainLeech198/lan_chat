const messagesEl = document.querySelector('#messages');
const membersEl = document.querySelector('#members');
const composer = document.querySelector('#composer');
const textInput = document.querySelector('#text');
const imageInput = document.querySelector('#image');
const replyPreview = document.querySelector('#reply-preview');
const connectionEl = document.querySelector('#connection');
const identityEl = document.querySelector('#identity');
let currentUser = null;
let socket = null;
let reconnectTimer = null;
const seenMessages = new Set();
let replyTarget = null;

textInput.addEventListener('paste', (event) => {
  const items = Array.from(event.clipboardData?.items || []);
  const images = items
    .filter((item) => item.type.startsWith('image/'))
    .map((item, index) => {
      const blob = item.getAsFile();
      if (!blob) return null;
      const extension = blob.type.split('/')[1]?.replace('jpeg', 'jpg') || 'png';
      const filename = `剪贴板图片-${Date.now()}-${index + 1}.${extension}`;
      return new File([blob], filename, { type: blob.type || 'image/png' });
    })
    .filter(Boolean);
  if (!images.length) return;

  event.preventDefault();
  sendFiles(images);
});
let contextMenu = null;
let longPressTimer = null;
let longPressOrigin = null;

function timeLabel(value) {
  return new Date(value).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function formatBytes(size) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

function appendMessageText(element, text, mentions) {
  const names = new Set(mentions || []);
  const pattern = /@([\w\-\u4e00-\u9fff]+)/g;
  let cursor = 0;
  for (const match of text.matchAll(pattern)) {
    if (!names.has(match[1])) continue;
    element.append(document.createTextNode(text.slice(cursor, match.index)));
    const mention = document.createElement('span');
    mention.className = 'mention';
    mention.textContent = match[0];
    element.append(mention);
    cursor = match.index + match[0].length;
  }
  element.append(document.createTextNode(text.slice(cursor)));
}

function showToast(text) {
  const toast = document.querySelector('#toast');
  toast.textContent = text;
  toast.classList.add('visible');
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => toast.classList.remove('visible'), 1500);
}

async function copyToClipboard(value) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(value);
    } else {
      const temporary = document.createElement('textarea');
      temporary.value = value;
      temporary.style.position = 'fixed';
      temporary.style.opacity = '0';
      document.body.append(temporary);
      temporary.select();
      const copied = document.execCommand('copy');
      temporary.remove();
      if (!copied) throw new Error('copy command failed');
    }
    showToast('已复制');
  } catch (error) {
    showToast('复制失败，请手动选择内容');
  }
}

function replySummary(message) {
  return message.text || message.file_name || message.image_name || '[附件]';
}

function startReply(message) {
  replyTarget = message;
  document.querySelector('#reply-name').textContent = message.sender_name;
  document.querySelector('#reply-text').textContent = replySummary(message).slice(0, 160);
  replyPreview.hidden = false;
  textInput.focus();
  closeContextMenu();
}

function clearReply() {
  replyTarget = null;
  replyPreview.hidden = true;
}

function removeMessage(id) {
  document.querySelector(`#message-${CSS.escape(String(id))}`)?.remove();
}

function closeContextMenu() {
  contextMenu?.remove();
  contextMenu = null;
}

function showContextMenu(message, x, y) {
  closeContextMenu();
  const menu = document.createElement('div');
  menu.className = 'message-context-menu';
  const addAction = (label, action, disabled = false, danger = false) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = label;
    button.disabled = disabled;
    if (danger) button.classList.add('danger');
    button.addEventListener('click', action);
    menu.append(button);
  };
  addAction('回复', () => startReply(message));
  addAction('复制文本', () => {
    copyToClipboard(message.text);
    closeContextMenu();
  }, !message.text);
  if (message.file_id) {
    const fileUrl = new URL(`/api/files/${encodeURIComponent(message.file_id)}`, location.href).href;
    addAction('复制文件链接', () => {
      copyToClipboard(fileUrl);
      closeContextMenu();
    });
    addAction(message.image_url ? '下载原图' : '下载文件', () => {
      const link = document.createElement('a');
      link.href = `/api/files/${encodeURIComponent(message.file_id)}`;
      link.click();
      closeContextMenu();
    });
  }
  if (message.sender_id === currentUser?.id) {
    addAction('删除这条消息', async () => {
      closeContextMenu();
      if (!confirm('删除后，群聊中的所有人都会看不到这条消息。继续吗？')) return;
      const response = await fetch(`/api/messages/${message.id}`, { method: 'DELETE' });
      if (!response.ok) {
        const result = await response.json();
        alert(result.detail || '删除失败');
      }
    }, false, true);
  }
  document.body.append(menu);
  menu.style.left = `${Math.max(8, Math.min(x, window.innerWidth - menu.offsetWidth - 8))}px`;
  menu.style.top = `${Math.max(8, Math.min(y, window.innerHeight - menu.offsetHeight - 8))}px`;
  contextMenu = menu;
}

function renderMessage(message) {
  if (seenMessages.has(message.id)) return;
  seenMessages.add(message.id);
  const article = document.createElement('article');
  article.id = `message-${message.id}`;
  article.className = `message${message.sender_id === currentUser?.id ? ' mine' : ''}`;
  const heading = document.createElement('div');
  heading.className = 'message-heading';
  const sender = document.createElement('strong');
  sender.textContent = message.sender_name;
  const time = document.createElement('time');
  time.textContent = timeLabel(message.created_at);
  heading.append(sender, time);
  article.append(heading);
  if (message.reply_to_id) {
    const reference = document.createElement('button');
    reference.type = 'button';
    reference.className = 'reply-reference';
    reference.textContent = `${message.reply_to_name || '成员'}：${message.reply_to_text || ''}`;
    reference.addEventListener('click', () => {
      const target = document.querySelector(`#message-${CSS.escape(String(message.reply_to_id))}`);
      target?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      target?.classList.add('message-highlight');
      setTimeout(() => target?.classList.remove('message-highlight'), 1100);
    });
    article.append(reference);
  }
  if (message.text) {
    const body = document.createElement('p');
    appendMessageText(body, message.text, message.mentions);
    article.append(body);
  }
  if (message.image_url) {
    const link = document.createElement('a');
    link.href = message.image_url;
    link.target = '_blank';
    link.rel = 'noopener';
    link.title = '打开原图';
    const image = document.createElement('img');
    image.src = message.image_url;
    image.alt = message.image_name || '聊天图片';
    image.loading = 'lazy';
    link.append(image);
    article.append(link);
    if (message.file_id) {
      const download = document.createElement('a');
      download.className = 'attachment-download';
      download.href = `/api/files/${encodeURIComponent(message.file_id)}`;
      download.textContent = `下载原图 · ${formatBytes(message.file_size || 0)}`;
      article.append(download);
    }
  } else if (message.file_id) {
    const attachment = document.createElement('a');
    attachment.className = 'file-attachment';
    attachment.href = `/api/files/${encodeURIComponent(message.file_id)}`;
    attachment.textContent = `${message.file_name || '下载文件'} · ${formatBytes(message.file_size || 0)}`;
    article.append(attachment);
  }
  const actions = document.createElement('div');
  actions.className = 'message-actions';
  const replyButton = document.createElement('button');
  replyButton.type = 'button';
  replyButton.textContent = '回复';
  replyButton.setAttribute('aria-label', '回复这条消息');
  replyButton.addEventListener('click', () => startReply(message));
  actions.append(replyButton);
  if (message.text) {
    const copyButton = document.createElement('button');
    copyButton.type = 'button';
    copyButton.textContent = '复制';
    copyButton.setAttribute('aria-label', '复制消息');
    copyButton.addEventListener('click', () => copyToClipboard(message.text));
    actions.append(copyButton);
  }
  const moreButton = document.createElement('button');
  moreButton.type = 'button';
  moreButton.textContent = '···';
  moreButton.setAttribute('aria-label', '更多消息操作');
  moreButton.addEventListener('click', (event) => {
    const rect = moreButton.getBoundingClientRect();
    showContextMenu(message, rect.right, rect.bottom);
    event.stopPropagation();
  });
  actions.append(moreButton);
  article.append(actions);
  article.addEventListener('contextmenu', (event) => {
    event.preventDefault();
    showContextMenu(message, event.clientX, event.clientY);
  });
  article.addEventListener('pointerdown', (event) => {
    if (event.pointerType !== 'touch') return;
    longPressOrigin = { x: event.clientX, y: event.clientY, message };
    clearTimeout(longPressTimer);
    longPressTimer = setTimeout(() => {
      if (longPressOrigin?.message === message) showContextMenu(message, event.clientX, event.clientY);
    }, 550);
  });
  article.addEventListener('pointermove', (event) => {
    if (!longPressOrigin) return;
    if (Math.hypot(event.clientX - longPressOrigin.x, event.clientY - longPressOrigin.y) > 12) {
      clearTimeout(longPressTimer);
      longPressOrigin = null;
    }
  });
  for (const eventName of ['pointerup', 'pointercancel', 'pointerleave']) {
    article.addEventListener(eventName, () => {
      clearTimeout(longPressTimer);
      longPressOrigin = null;
    });
  }
  messagesEl.append(article);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function renderMembers(users) {
  membersEl.replaceChildren();
  for (const user of users) {
    const item = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = user.name + (user.id === currentUser?.id ? '（我）' : '');
    button.addEventListener('click', () => {
      const mention = `@${user.name} `;
      const start = textInput.selectionStart;
      const end = textInput.selectionEnd;
      textInput.setRangeText(mention, start, end, 'end');
      textInput.focus();
    });
    item.append(button);
    membersEl.append(item);
  }
  document.querySelector('#member-count').textContent = users.length;
}

function askNickname() {
  const dialog = document.querySelector('#nickname-dialog');
  const form = document.querySelector('#nickname-form');
  const input = document.querySelector('#nickname');
  const errorEl = document.querySelector('#nickname-error');
  const submit = form.querySelector('button');
  dialog.oncancel = (event) => event.preventDefault();
  return new Promise((resolve) => {
    form.onsubmit = async (event) => {
      event.preventDefault();
      if (submit.disabled) return;
      submit.disabled = true;
      errorEl.hidden = true;
      input.removeAttribute('aria-invalid');
      try {
        const response = await fetch('/api/me', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ nickname: input.value.trim() }),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || '无法加入聊天室');
        dialog.close();
        resolve(result);
      } catch (error) {
        errorEl.textContent = error instanceof TypeError ? '无法连接到聊天室，请重试' : error.message;
        errorEl.hidden = false;
        input.setAttribute('aria-invalid', 'true');
        input.focus();
      } finally {
        submit.disabled = false;
      }
    };
    dialog.showModal();
  });
}

async function getChatData(path) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10000);
  try {
    const response = await fetch(path, { cache: 'no-store', signal: controller.signal });
    if (!response.ok) throw new Error(`${path} HTTP ${response.status}`);
    return await response.json();
  } finally {
    clearTimeout(timeout);
  }
}

function retryConnection(reason) {
  connectionEl.textContent = reason + '，正在重连…';
  connectionEl.classList.remove('connected');
  clearTimeout(reconnectTimer);
  reconnectTimer = setTimeout(connect, 2000);
}

async function connect() {
  try {
    currentUser = (await getChatData('/api/me')) || await askNickname();
    identityEl.textContent = `我的身份：${currentUser.name}`;
  } catch (error) {
    console.error(error);
    retryConnection('获取身份失败');
    return;
  }

  // The server sends the current roster immediately after WebSocket acceptance.
  try {
    const history = await getChatData('/api/history');
    history.forEach(renderMessage);
  } catch (error) {
    console.error(error);
    showToast('历史消息加载不完整，可刷新重试');
  }

  const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
  try {
    socket = new WebSocket(`${scheme}://${location.host}/ws`);
  } catch (error) {
    console.error(error);
    retryConnection('实时连接失败');
    return;
  }
  socket.addEventListener('open', () => {
    connectionEl.textContent = '已连接';
    connectionEl.classList.add('connected');
  });
  socket.addEventListener('message', (event) => {
    const data = JSON.parse(event.data);
    if (data.type === 'message') {
      const message = data.message;
      const shouldNotify = !seenMessages.has(message.id) && message.sender_id !== currentUser.id;
      renderMessage(message);
      if (shouldNotify) {
        const mentioned = message.mentions?.includes(currentUser.name);
        showToast(mentioned ? `${message.sender_name} @ 了你` : `${message.sender_name} 发来新消息`);
      }
    }
    if (data.type === 'presence') renderMembers(data.users);
    if (data.type === 'messages_deleted') data.ids.forEach(removeMessage);
    if (data.type === 'error') alert(data.message);
  });
  socket.addEventListener('close', () => {
    retryConnection('连接中断');
  });
}

composer.addEventListener('submit', (event) => {
  event.preventDefault();
  const text = textInput.value.trim();
  if (!text || !socket || socket.readyState !== WebSocket.OPEN) return;
  socket.send(JSON.stringify({ type: 'message', text, reply_to_id: replyTarget?.id || null }));
  textInput.value = '';
  clearReply();
});

document.querySelector('#reply-cancel').addEventListener('click', clearReply);
document.addEventListener('click', (event) => {
  if (contextMenu && !contextMenu.contains(event.target)) closeContextMenu();
});
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape') closeContextMenu();
});

const chatPanel = document.querySelector('.chat-panel');
const isFileDrag = (event) => event.dataTransfer?.types.includes('Files');

window.addEventListener('dragover', (event) => {
  if (!isFileDrag(event)) return;
  event.preventDefault();
  const canDrop = chatPanel.contains(event.target) && !!currentUser && !imageInput.disabled;
  event.dataTransfer.dropEffect = canDrop ? 'copy' : 'none';
  chatPanel.classList.toggle('file-drag-over', canDrop);
});

chatPanel.addEventListener('dragleave', (event) => {
  if (!chatPanel.contains(event.relatedTarget)) chatPanel.classList.remove('file-drag-over');
});

window.addEventListener('drop', (event) => {
  chatPanel.classList.remove('file-drag-over');
  if (!isFileDrag(event)) return;
  event.preventDefault();
  if (!chatPanel.contains(event.target)) return;
  sendFiles(Array.from(event.dataTransfer.files), true);
});

function uploadFile(file, updateProgress) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open('POST', '/api/files');
    request.responseType = 'json';
    request.setRequestHeader('Content-Type', 'application/octet-stream');
    request.setRequestHeader('X-File-Name', encodeURIComponent(file.name));
    request.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total) {
        updateProgress(`${Math.min(99, Math.floor(event.loaded / event.total * 100))}%`);
      }
    };
    request.upload.onload = () => updateProgress('等待服务器保存…');
    request.onload = () => {
      if (request.status >= 200 && request.status < 300) resolve();
      else reject(new Error(request.response?.detail || '文件发送失败'));
    };
    request.onerror = request.onabort = () => reject(new Error('上传连接已断开'));
    request.send(file);
  });
}

async function sendFiles(files, confirmDrop = false) {
  if (!currentUser || !files.length || imageInput.disabled) return;
  if (files.length > 10) {
    alert('一次最多发送 10 个文件');
    return;
  }
  const oversized = files.find((file) => file.size > 1024 ** 3);
  if (oversized) {
    alert(`${oversized.name} 超过单文件 1 GiB 限制`);
    return;
  }
  if (confirmDrop) {
    const details = files.map((file) => `${file.name}（${formatBytes(file.size)}）`).join('\n');
    if (!confirm(`发送以下 ${files.length} 个文件？\n\n${details}`)) return;
  }

  const status = document.querySelector('#upload-status');
  const progress = document.querySelector('#upload-progress');
  imageInput.disabled = true;
  status.hidden = false;
  let sent = 0;
  try {
    for (const file of files) {
      const prefix = `正在发送 ${sent + 1}/${files.length}：${file.name} · `;
      progress.textContent = `${prefix}0%`;
      await uploadFile(file, (value) => { progress.textContent = prefix + value; });
      sent += 1;
    }
    showToast(`已发送 ${sent} 个文件`);
  } catch (error) {
    alert(`未能确认「${files[sent].name}」已发送：${error.message}\n已确认发送 ${sent} 个，剩余 ${files.length - sent - 1} 个未发送。`);
  } finally {
    imageInput.disabled = false;
    status.hidden = true;
    progress.textContent = '';
  }
}

imageInput.addEventListener('change', () => {
  const files = Array.from(imageInput.files);
  imageInput.value = '';
  sendFiles(files);
});

fetch('/api/capabilities', { cache: 'no-store' })
  .then((response) => response.ok ? response.json() : null)
  .then((capabilities) => {
    if (capabilities?.can_manage_history === true) document.querySelector('#admin-link').hidden = false;
  })
  .catch(() => {});

connect();
