(() => {
  const createForm = document.getElementById("supportTicketForm");
  const lookupForm = document.getElementById("lookupTicketForm");
  const statusEl = document.getElementById("supportStatus");
  const view = document.getElementById("ticketView");
  let imageUrl = null;

  function setStatus(message, error = false) {
    statusEl.textContent = message;
    statusEl.classList.toggle("text-red-300", error);
    statusEl.classList.toggle("text-slate-300", !error);
  }

  async function readImage(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error("Could not read the selected image."));
      reader.onload = () => resolve(String(reader.result).split(",")[1]);
      reader.readAsDataURL(file);
    });
  }

  async function requestJson(url, options = {}) {
    const response = await fetch(url, {
      ...options,
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    });
    let data;
    try { data = await response.json(); } catch { throw new Error(`Support service returned ${response.status}.`); }
    if (!response.ok) {
      const detail = typeof data.detail === "string" ? data.detail : "Request failed.";
      throw new Error(detail);
    }
    return data;
  }

  function renderMessages(messages) {
    const container = document.getElementById("ticketMessages");
    container.replaceChildren();
    if (!messages || !messages.length) {
      const empty = document.createElement("p");
      empty.className = "text-sm text-slate-400";
      empty.textContent = "No replies yet.";
      container.appendChild(empty);
      return;
    }
    messages.forEach((message) => {
      const card = document.createElement("article");
      card.className = "rounded-lg border border-slate-800 bg-slate-950 p-4";
      const heading = document.createElement("p");
      heading.className = "text-xs font-semibold text-blue-300";
      const time = message.created_at ? new Date(message.created_at).toLocaleString() : "";
      heading.textContent = `${message.author === "support" ? "Support" : "You"} · ${time}`;
      const body = document.createElement("p");
      body.className = "mt-2 whitespace-pre-wrap break-words text-sm";
      body.textContent = message.message || "";
      card.append(heading, body);
      container.appendChild(card);
    });
  }

  async function loadTicket(ticketId) {
    setStatus("Loading ticket (encrypted at rest with a server-managed key, not end-to-end)…");
    const data = await requestJson(`/support/tickets/${encodeURIComponent(ticketId)}`, {
      method: "GET",
    });
    document.getElementById("ticketViewTitle").textContent = data.title;
    document.getElementById("ticketViewMeta").textContent = `${data.ticket_id} · Created ${new Date(data.created_at).toISOString().replace("T", " ").slice(0, 19)} UTC`;
    document.getElementById("ticketViewStatus").textContent = String(data.status || "OPEN").replaceAll("_", " ");
    document.getElementById("ticketViewDescription").textContent = data.description;
    renderMessages(data.messages);
    const imageSection = document.getElementById("supportImageView");
    if (imageUrl) URL.revokeObjectURL(imageUrl);
    if (data.image_b64) {
      const binary = atob(data.image_b64);
      const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
      const mime = data.image_mime === "image/jpeg" ? "image/jpeg" : "image/png";
      const blob = new Blob([bytes], { type: mime });
      imageUrl = URL.createObjectURL(blob);
      document.getElementById("supportImagePreview").src = imageUrl;
      const download = document.getElementById("supportImageDownload");
      const extension = mime === "image/jpeg" ? "jpg" : "png";
      const name = (data.image_filename || "proof-image").replace(/\.[^.]+$/, "") || "proof-image";
      download.href = imageUrl;
      download.download = `${name}.${extension}`;
      imageSection.classList.remove("hidden");
    } else {
      imageSection.classList.add("hidden");
    }
    view.classList.remove("hidden");
    setStatus("Ticket loaded. Stored encrypted with a server-managed key (not end-to-end).");
  }

  if (createForm) {
    createForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = document.getElementById("submitSupportTicket");
      button.disabled = true;
      try {
        const payload = {
          title: document.getElementById("supportTitle").value.trim(),
          description: document.getElementById("supportDescription").value.trim(),
        };
        const image = document.getElementById("supportImage").files[0];
        if (image) {
          if (image.size > 5 * 1024 * 1024) throw new Error("Proof image exceeds 5 MiB.");
          const extension = image.name.split(".").pop().toLowerCase();
          const mime = extension === "jpg" || extension === "jpeg" ? "image/jpeg" : extension === "png" ? "image/png" : "";
          if (!mime) throw new Error("Choose a PNG or JPEG image.");
          payload.image_b64 = await readImage(image);
          payload.image_filename = image.name;
          payload.image_mime = mime;
        }
        const ticket = await requestJson("/support/tickets", { method: "POST", body: JSON.stringify(payload) });
        document.getElementById("lookupTicketId").value = ticket.ticket_id;
        setStatus(`Ticket submitted: ${ticket.ticket_id}. Encrypted at rest with a server-managed key (not end-to-end).`);
        await loadTicket(ticket.ticket_id);
      } catch (error) {
        setStatus(`Ticket could not be submitted: ${error.message}`, true);
      } finally {
        button.disabled = false;
      }
    });
  }

  if (lookupForm) {
    lookupForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = document.getElementById("lookupTicketButton");
      button.disabled = true;
      try {
        await loadTicket(document.getElementById("lookupTicketId").value.trim());
      } catch (error) {
        setStatus(`Ticket could not be loaded: ${error.message}`, true);
      } finally {
        button.disabled = false;
      }
    });
  }
})();
