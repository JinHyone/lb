let chatHistorySeq = 0;
let chatHistoryUid = null;
let chatHistoryBefore = null;
let chatHistoryState = 'normal';
const chatImageUrls = new Set();

function clearChatImages() {
  for (const url of chatImageUrls) URL.revokeObjectURL(url);
  chatImageUrls.clear();
}

function resetChatHistory() {
  ++chatHistorySeq;
  chatHistoryUid = null;
  chatHistoryBefore = null;
  clearChatImages();
  $('chat-history').hidden = true;
  $('chat-list').replaceChildren();
  $('chat-more').hidden = true;
  $('chat-scope').value = 'all';
  setChatHistoryState('normal');
}

function renderChatMessage(m) {
  const item = node('div', '', 'chat-entry');
  item.style.cssText = 'border-bottom:1px solid var(--line);padding:12px 0;overflow-wrap:anywhere';
  const date = new Date(m.created_at);
  const time = Number.isNaN(date.getTime()) ? m.created_at : date.toLocaleString('ko-KR', {timeZone:'Asia/Seoul'});
  item.append(node('small', time + ' · ' + (m.is_main ? '본방' : m.chat_id)));
  if (m.unsent_at) {
    const date = new Date(m.unsent_at);
    const label = Number.isNaN(date.getTime()) ? m.unsent_at : date.toLocaleString('ko-KR', {timeZone:'Asia/Seoul'});
    item.append(node('small', '삭제 · ' + label));
  }
  if (m.message_type === 'text') {
    const content = node('p', m.message_text || '');
    content.style.whiteSpace = 'pre-wrap';
    item.append(content);
  } else if (m.message_type === 'image') {
    if (m.media_status === 'ready') {
      const button = node('button', '이미지 보기');
      const holder = node('div', '');
      item.append(button, holder);
      button.onclick = async () => {
        button.disabled = true;
        const seq = chatHistorySeq;
        try {
          const response = await fetch('/api/dashboard/message-image/' + encodeURIComponent(m.id), {
            headers:{'X-Admin-Token':adminToken}, cache:'no-store'
          });
          if (!response.ok) throw Error('이미지를 불러오지 못했습니다.');
          const blob = await response.blob();
          if (seq !== chatHistorySeq || !holder.isConnected) return;
          const url = URL.createObjectURL(blob);
          chatImageUrls.add(url);
          const img = document.createElement('img');
          img.src = url;
          img.alt = '사용자가 보낸 이미지';
          img.style.cssText = 'display:block;max-width:100%;max-height:360px;object-fit:contain;margin-top:8px';
          holder.replaceChildren(img);
          button.hidden = true;
        } catch (error) {
          if (holder.isConnected) holder.textContent = error.message;
        } finally { button.disabled = false; }
      };
    } else {
      item.append(node('p', ['pending','processing'].includes(m.media_status) ? '이미지 저장 중' : '이미지 저장 불가', 'hint'));
    }
  } else {
    const labels = {video:'동영상', audio:'음성', sticker:'스티커', location:'위치', file:'파일'};
    item.append(node('p', '[' + (labels[m.message_type] || m.message_type) + ']', 'hint'));
  }
  return item;
}

async function loadChatHistory(uid, append = false) {
  if (!uid) return;
  const seq = ++chatHistorySeq;
  const list = $('chat-list'), more = $('chat-more');
  chatHistoryUid = uid;
  $('chat-history').hidden = false;
  more.disabled = true;
  if (!append) {
    clearChatImages();
    chatHistoryBefore = null;
    list.textContent = '조회 중…';
    more.hidden = true;
  }
  const params = new URLSearchParams({user_id:uid, scope:$('chat-scope').value, state:chatHistoryState});
  if (append && chatHistoryBefore) params.set('before', chatHistoryBefore);
  try {
    const response = await fetch('/api/dashboard/user/messages?' + params, {
      headers:{'X-Admin-Token':adminToken}, cache:'no-store'
    });
    if (!response.ok) throw Error(response.status === 409 ? '본방이 설정되지 않았습니다.' : '채팅 기록 조회 실패');
    const data = await response.json();
    if (seq !== chatHistorySeq) return;
    if (!append) list.replaceChildren();
    for (const message of data.messages) list.append(renderChatMessage(message));
    if (!list.childNodes.length) list.textContent = chatHistoryState === 'deleted' ? '삭제된 기록이 없습니다.' : '보존된 채팅 기록이 없습니다.';
    chatHistoryBefore = data.next_before;
    more.hidden = !chatHistoryBefore;
  } catch (error) {
    if (seq === chatHistorySeq) {
      if (append) list.append(node('p', error.message, 'error'));
      else list.textContent = error.message;
    }
  } finally {
    if (seq === chatHistorySeq) more.disabled = false;
  }
}

$('chat-scope').onchange = () => loadChatHistory(chatHistoryUid);
$('chat-more').onclick = () => loadChatHistory(chatHistoryUid, true);

$('chat-refresh').onclick = () => loadChatHistory(chatHistoryUid);

function setChatHistoryState(state) {
  chatHistoryState = state;
  $('chat-normal').setAttribute('aria-pressed', String(state === 'normal'));
  $('chat-deleted').setAttribute('aria-pressed', String(state === 'deleted'));
}
$('chat-normal').onclick = () => { setChatHistoryState('normal'); loadChatHistory(chatHistoryUid); };
$('chat-deleted').onclick = () => { setChatHistoryState('deleted'); loadChatHistory(chatHistoryUid); };
