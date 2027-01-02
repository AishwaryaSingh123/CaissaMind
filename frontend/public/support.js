(() => {
  const API = (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1') && window.location.port === '3000'
    ? `http://${window.location.hostname}:8000`
    : '';
  const token = window.AuthSession.getToken();
  const list = document.getElementById('ticketList');
  let activeTicketId = null;

  function logout() {
    window.AuthSession.clearSession(); localStorage.removeItem('user_email');
    location.href = 'auth.html';
  }
  window.logout = logout;
  if (!token) { location.href = 'auth.html'; return; }

  async function api(path, options = {}) {
    const response = await window.AuthSession.authenticatedFetch(`${API}${path}`, { ...options, headers: {
      Authorization: `Bearer ${token}`, ...(options.body ? {'Content-Type':'application/json'} : {}), ...(options.headers || {})
    }});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`);
    return data;
  }
  function text(tag, className, value) { const node = document.createElement(tag); node.className = className; node.textContent = value || ''; return node; }
  function setStatus(status) {
    const badge = document.getElementById('statusBadge'); const completed = status === 'COMPLETED';
    badge.textContent = completed ? 'Completed' : 'Open';
    badge.className = `rounded-full border px-3 py-1 text-xs font-semibold ${completed ? 'border-emerald-700 text-emerald-300' : 'border-amber-700 text-amber-300'}`;
  }
  async function loadTicket(ticketId) {
    const ticket = await api(`/api/support/tickets/${encodeURIComponent(ticketId)}`);
    activeTicketId = ticket.ticket_id;
    document.getElementById('loaded').classList.remove('hidden');
    document.getElementById('ticketId').textContent = ticket.ticket_id;
    document.getElementById('ticketTitle').textContent = ticket.title;
    document.getElementById('createdAt').textContent = `Created ${new Date(ticket.created_at).toLocaleString()}`;
    setStatus(ticket.status);
    const completed = ticket.status === 'COMPLETED';
    const replyForm = document.getElementById('replyForm');
    replyForm.querySelector('textarea').disabled = completed;
    replyForm.querySelector('button').disabled = completed;
    document.getElementById('replyStatus').textContent = completed ? 'This ticket is completed. Replies are disabled.' : '';
    const conversation = document.getElementById('conversation'); conversation.replaceChildren();
    conversation.appendChild(text('p', 'whitespace-pre-wrap break-words rounded-lg border border-border-color bg-bg-secondary p-3 text-sm', ticket.description));
    if (ticket.image_b64) {
      const proof = document.createElement('img');
      proof.src = `data:${ticket.image_mime || 'image/png'};base64,${ticket.image_b64}`;
      proof.alt = ticket.image_filename || 'Ticket image proof';
      proof.className = 'max-h-80 max-w-full rounded-lg border border-border-color object-contain';
      conversation.appendChild(proof);
    }
    for (const item of ticket.messages || []) {
      const card = document.createElement('div'); card.className = 'rounded-lg border border-border-color bg-bg-secondary p-3';
      card.appendChild(text('p', 'text-[11px] font-semibold text-accent-gold', `${item.author === 'support' ? 'Support' : 'You'} · ${item.created_at ? new Date(item.created_at).toLocaleString() : ''}`));
      card.appendChild(text('p', 'mt-1 whitespace-pre-wrap break-words text-sm', item.message)); conversation.appendChild(card);
    }
    await loadList();
  }
  async function loadList() {
    const status = document.getElementById('listStatus'); status.textContent = 'Loading tickets…'; list.replaceChildren();
    try {
      const data = await api('/api/support/tickets');
      if (!data.tickets.length) list.appendChild(text('p', 'rounded border border-border-color p-3 text-sm text-text-muted', 'You have no support tickets yet.'));
      for (const ticket of data.tickets) {
        const button = document.createElement('button'); button.type='button'; button.className='w-full rounded-lg border border-border-color bg-bg-secondary p-3 text-left hover:bg-bg-hover';
        button.appendChild(text('span', 'block truncate text-sm font-medium', ticket.title));
        const completed = ticket.status === 'COMPLETED';
        button.appendChild(text('span', 'mt-1 block text-xs text-text-secondary', `${ticket.ticket_id.slice(0,8)}… · ${new Date(ticket.created_at).toLocaleString()} · ${completed ? 'Completed' : 'Open'}`));
        button.addEventListener('click', () => loadTicket(ticket.ticket_id).catch(showError)); list.appendChild(button);
      }
      status.textContent = `${data.tickets.length} ticket${data.tickets.length === 1 ? '' : 's'}`;
    } catch (error) { status.textContent = error.message; }
  }
  function showError(error) { document.getElementById('replyStatus').textContent = error.message; }
  document.getElementById('refresh').addEventListener('click', loadList);
  document.getElementById('newTicket').addEventListener('submit', async event => {
    event.preventDefault(); const button = document.getElementById('submitTicket'); button.disabled = true;
    const status = document.getElementById('formStatus'); status.textContent = 'Encrypting and sending…';
    try {
      const payload = {title:document.getElementById('title').value.trim(),description:document.getElementById('description').value.trim()};
      const image = document.getElementById('proofImage').files[0];
      if (image) {
        const ext = image.name.split('.').pop().toLowerCase();
        const mime = ext === 'png' ? 'image/png' : (['jpg','jpeg'].includes(ext) ? 'image/jpeg' : image.type);
        if (!['image/png','image/jpeg'].includes(mime) || image.size > 5 * 1024 * 1024) throw new Error('Choose a PNG or JPEG image up to 5 MiB.');
        payload.image_b64 = await new Promise((resolve,reject) => { const reader = new FileReader(); reader.onerror=()=>reject(new Error('Could not read the image.')); reader.onload=()=>resolve(String(reader.result).split(',')[1]); reader.readAsDataURL(image); });
        payload.image_filename = image.name;
        payload.image_mime = mime;
      }
      const ticket = await api('/api/support/tickets', { method:'POST', body:JSON.stringify(payload) });
      status.textContent = `Ticket created · ${ticket.ticket_id}`; event.target.reset(); await loadTicket(ticket.ticket_id);
    } catch (error) { status.textContent = error.message; }
    finally { button.disabled = false; }
  });
  document.getElementById('replyForm').addEventListener('submit', async event => {
    event.preventDefault(); if (!activeTicketId) return;
    if (document.getElementById('statusBadge').textContent === 'Completed') {
      document.getElementById('replyStatus').textContent = 'This ticket is completed. Replies are disabled.'; return;
    }
    const button = event.submitter; button.disabled = true;
    const status = document.getElementById('replyStatus'); status.textContent = 'Sending reply…';
    try {
      await api(`/api/support/tickets/${encodeURIComponent(activeTicketId)}/replies`, {method:'POST',body:JSON.stringify({message:document.getElementById('replyText').value.trim()})});
      document.getElementById('replyText').value = ''; status.textContent = 'Reply sent. Status is Open.'; await loadTicket(activeTicketId);
    } catch (error) { status.textContent = error.message; }
    finally { button.disabled = false; }
  });
  loadList();
})();
