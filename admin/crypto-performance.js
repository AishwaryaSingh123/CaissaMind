(() => {
  const ticketForm = document.getElementById("secureTicketForm");
  if (!ticketForm) return;

  const ticketStatus = document.getElementById("cryptoTicketStatus");
  const benchmarkStatus = document.getElementById("cryptoBenchmarkStatus");
  const benchmarkBody = document.getElementById("cryptoBenchmarkBody");
  const chart = document.getElementById("cryptoBenchmarkChart");
  const reportButton = document.getElementById("runCryptoBenchmark");
  const reportDownloadButton = document.getElementById("downloadCryptoReport");
  const simulationButton = document.getElementById("runSecuritySimulation");
  const simulationStatus = document.getElementById("simulationStatus");
  const simulationDownloadButton = document.getElementById("downloadSimulationPcap");
  const allowedImageTypes = new Set(["image/jpeg", "image/png"]);

  function getNormalizedMimeType(file) {
    if (!file) return null;
    let type = (file.type || "").toLowerCase().trim();
    const ext = (file.name || "").split(".").pop()?.toLowerCase();
    const extMap = {
      png: "image/png",
      jpg: "image/jpeg",
      jpeg: "image/jpeg",
    };
    if (ext && extMap[ext]) {
      type = extMap[ext];
    }
    if (type === "image/jpg" || type === "image/pjpeg") type = "image/jpeg";
    return allowedImageTypes.has(type) ? type : null;
  }
  let latestTicket = null;
  let latestReport = null;
  let latestDecryptedTicket = null;
  let latestSimulation = null;
  let decryptedImageUrl = null;

  async function getAdminHeaders() {
    const token = localStorage.getItem("admin_token") || sessionStorage.getItem("admin_token");
    if (!token) {
      window.location.href = "index.html";
      throw new Error("Admin login required.");
    }
    return { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
  }

  async function requestJson(url, options, fallbackMessage) {
    let response;
    try {
      response = await fetch(url, options);
    } catch (error) {
      throw new Error(
        `Cannot reach the admin API at ${window.location.origin}. Restart the admin server on port 9000 and reload this page.`,
        { cause: error },
      );
    }

    let data;
    try {
      data = await response.json();
    } catch (error) {
      throw new Error(`Admin API returned an unreadable response (${response.status}).`, { cause: error });
    }
    if (!response.ok) {
      let message = fallbackMessage;
      if (typeof data.detail === "string") {
        message = data.detail;
      } else if (Array.isArray(data.detail)) {
        message = data.detail
          .map((item) => {
            const loc = Array.isArray(item.loc)
              ? item.loc.filter((part) => part !== "body").join(".")
              : "";
            return loc ? `${loc}: ${item.msg}` : (item.msg || JSON.stringify(item));
          })
          .join(", ");
      } else if (data.detail && typeof data.detail === "object") {
        message = JSON.stringify(data.detail);
      }
      throw new Error(message || fallbackMessage);
    }
    return data;
  }

  function showStatus(element, message, isError = false) {
    element.textContent = message;
    element.classList.toggle("text-red-300", isError);
    element.classList.toggle("text-text-secondary", !isError);
  }

  function renderAdminMessages(messages) {
    const container = document.getElementById("adminTicketMessages");
    if (!container) return;
    container.replaceChildren();
    if (!messages || messages.length === 0) {
      const empty = document.createElement("p");
      empty.className = "text-[11px] text-text-muted";
      empty.textContent = "No replies yet.";
      container.appendChild(empty);
      return;
    }
    messages.forEach((message) => {
      const card = document.createElement("div");
      card.className = "rounded border border-border-color bg-bg-secondary p-3";
      const heading = document.createElement("p");
      heading.className = "text-[10px] text-blue-300 font-semibold";
      heading.textContent = `${message.author === "support" ? "Support" : "Customer"} · ${message.created_at ? new Date(message.created_at).toLocaleString() : ""}`;
      const body = document.createElement("p");
      body.className = "mt-1 whitespace-pre-wrap break-words text-xs text-text-primary";
      body.textContent = message.message || "";
      card.append(heading, body);
      container.appendChild(card);
    });
  }

  function setLoadedTicketStatus(status) {
    const value = status === "COMPLETED" ? "COMPLETED" : "OPEN";
    const select = document.getElementById("ticketStatusSelect");
    const label = document.getElementById("ticketCurrentStatus");
    if (select) select.value = value;
    if (label) label.textContent = value === "COMPLETED" ? "Completed" : "Open";
  }

  function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.setAttribute("type", blob.type || "application/octet-stream");
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function crc32(bytes) {
    let crc = 0xffffffff;
    for (const byte of bytes) {
      crc ^= byte;
      for (let bit = 0; bit < 8; bit++) {
        crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0);
      }
    }
    return (crc ^ 0xffffffff) >>> 0;
  }

  function makePngChunk(type, data) {
    const chunk = new Uint8Array(data.length + 12);
    const view = new DataView(chunk.buffer);
    view.setUint32(0, data.length, false);
    chunk.set(new TextEncoder().encode(type), 4);
    chunk.set(data, 8);
    view.setUint32(
      chunk.length - 4,
      crc32(chunk.subarray(4, chunk.length - 4)),
      false
    );
    return chunk;
  }

  function parsePng(bytes) {
    const signature = [137, 80, 78, 71, 13, 10, 26, 10];
    if (!signature.every((byte, index) => bytes[index] === byte)) {
      throw new Error("The selected file is not a PNG.");
    }
    const view = new DataView(
      bytes.buffer,
      bytes.byteOffset,
      bytes.byteLength
    );
    const chunks = [];
    for (let offset = 8; offset + 12 <= bytes.length;) {
      const length = view.getUint32(offset, false);
      const end = offset + length + 12;
      if (end > bytes.length) {
        throw new Error("The PNG is incomplete or damaged.");
      }
      const type = String.fromCharCode(
        ...bytes.subarray(offset + 4, offset + 8)
      );
      const expectedCrc = view.getUint32(end - 4, false);
      const actualCrc = crc32(bytes.subarray(offset + 4, end - 4));
      if (actualCrc !== expectedCrc) {
        throw new Error("PNG integrity check failed.");
      }
      chunks.push({
        type,
        offset,
        data: bytes.subarray(offset + 8, end - 4)
      });
      if (type === "IEND") return chunks;
      offset = end;
    }
    throw new Error("PNG end marker was not found.");
  }

  async function createEncryptedPng(canvas, encryptionPackage) {
    if (!encryptionPackage) {
      throw new Error("The encryption package is missing.");
    }
    const previewBlob = await new Promise((resolve, reject) => {
      canvas.toBlob(
        blob => blob
          ? resolve(blob)
          : reject(new Error("Could not generate the PNG.")),
        "image/png"
      );
    });
    const pngBytes = new Uint8Array(await previewBlob.arrayBuffer());
    const chunks = parsePng(pngBytes);
    const endChunk = chunks.find(chunk => chunk.type === "IEND");
    const payload = new TextEncoder().encode(JSON.stringify({
      format: "ticket-encrypted-png",
      version: 1,
      encryption_package: encryptionPackage
    }));
    const packageChunk = makePngChunk("enCp", payload);
    return new Blob([
      pngBytes.subarray(0, endChunk.offset),
      packageChunk,
      pngBytes.subarray(endChunk.offset)
    ], { type: "image/png" });
  }

  async function extractEncryptionPackage(file) {
    const bytes = new Uint8Array(await file.arrayBuffer());
    const chunks = parsePng(bytes);
    const packages = chunks.filter(chunk => chunk.type === "enCp");
    if (packages.length !== 1) {
      throw new Error("Expected exactly one embedded encryption package.");
    }
    const payload = JSON.parse(
      new TextDecoder("utf-8", { fatal: true }).decode(packages[0].data)
    );
    if (
      payload.format !== "ticket-encrypted-png" ||
      payload.version !== 1 ||
      !payload.encryption_package
    ) {
      throw new Error("Unsupported encrypted PNG package.");
    }
    return payload.encryption_package;
  }

  function base64ToBlob(value, mimeType) {
    const binary = atob(value);
    const bytes = new Uint8Array(binary.length);
    for (let index = 0; index < binary.length; index += 1) {
      bytes[index] = binary.charCodeAt(index);
    }
    return new Blob([bytes], { type: mimeType });
  }

  function readFileAsBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error("Could not read the selected proof image."));
      reader.onload = () => {
        const result = String(reader.result || "");
        const separator = result.indexOf(",");
        if (separator < 0) {
          reject(new Error("The selected image could not be encoded."));
          return;
        }
        resolve(result.slice(separator + 1));
      };
      reader.readAsDataURL(file);
    });
  }

  let selectedProofFile = null;
  const imageInput = document.getElementById("ticketProofImage");
  const browseButton = document.getElementById("browseTicketProof");
  const clearButton = document.getElementById("clearTicketProof");
  const filenameLabel = document.getElementById("ticketProofFilename");
  const dropZone = document.getElementById("ticketDropZone");
  const previewContainer = document.getElementById("ticketProofPreviewContainer");
  const previewThumbnail = document.getElementById("ticketProofThumbnail");
  const previewMeta = document.getElementById("ticketProofPreviewMeta");

  function setProofImage(file) {
    if (!file) {
      clearProofImage();
      return;
    }
    const mime = getNormalizedMimeType(file);
    if (!mime) {
      showStatus(ticketStatus, "Unsupported image type. Choose a PNG or JPEG file.", true);
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      showStatus(ticketStatus, "Proof image exceeds the 5 MiB limit.", true);
      return;
    }
    selectedProofFile = file;
    if (filenameLabel) {
      filenameLabel.textContent = `${file.name} · ${(file.size / 1024).toFixed(1)} KiB`;
    }
    if (clearButton) clearButton.classList.remove("hidden");

    if (previewContainer && previewThumbnail && previewMeta) {
      const reader = new FileReader();
      reader.onload = () => {
        previewThumbnail.src = reader.result;
        previewMeta.textContent = `${file.name} (${(file.size / 1024).toFixed(1)} KiB) · MIME: ${mime}`;
        previewContainer.classList.remove("hidden");
        previewContainer.style.display = "flex";
      };
      reader.readAsDataURL(file);
    }
    showStatus(ticketStatus, `Proof image "${file.name}" attached. Ready to encrypt.`, false);
  }

  function clearProofImage() {
    selectedProofFile = null;
    if (imageInput) imageInput.value = "";
    if (filenameLabel) filenameLabel.textContent = "No file selected";
    if (clearButton) clearButton.classList.add("hidden");
    if (previewContainer) {
      previewContainer.classList.add("hidden");
      previewContainer.style.display = "";
    }
    if (previewThumbnail) previewThumbnail.src = "";
  }

  if (browseButton && imageInput && true) {
    browseButton.addEventListener("click", () => imageInput.click());
  }
  if (clearButton) {
    clearButton.addEventListener("click", clearProofImage);
  }
  if (imageInput) {
    imageInput.addEventListener("change", () => {
      const file = imageInput.files && imageInput.files[0];
      if (file) {
        setProofImage(file);
      } else {
        clearProofImage();
      }
    });
  }

  if (dropZone) {
    ["dragenter", "dragover"].forEach((eventName) => {
      dropZone.addEventListener(eventName, (e) => {
        e.preventDefault();
        dropZone.classList.add("border-blue-500", "bg-blue-950/20");
      });
    });
    ["dragleave", "drop"].forEach((eventName) => {
      dropZone.addEventListener(eventName, (e) => {
        e.preventDefault();
        dropZone.classList.remove("border-blue-500", "bg-blue-950/20");
      });
    });
    dropZone.addEventListener("drop", (e) => {
      e.preventDefault();
      const files = e.dataTransfer?.files;
      if (files && files.length > 0) {
        setProofImage(files[0]);
      }
    });
  }

  document.addEventListener("paste", (e) => {
    const active = document.activeElement;
    if (active && (active.id === "ticketTitle" || active.id === "ticketDescription")) {
      return;
    }
    if (e.clipboardData?.items) {
      for (const item of e.clipboardData.items) {
        if (item.kind === "file" && item.type.startsWith("image/")) {
          const file = item.getAsFile();
          if (file) {
            e.preventDefault();
            setProofImage(file);
            break;
          }
        }
      }
    }
  });

  function renderNoiseImage(ciphertextBase64, canvasElement) {
    if (!canvasElement) throw new Error("Could not create the encrypted image preview.");
    const context = canvasElement.getContext("2d");
    const binary = atob(ciphertextBase64);
    const pixels = context.createImageData(canvasElement.width, canvasElement.height);
    for (let index = 0; index < pixels.data.length; index += 4) {
      const sourceIndex = (index / 4 * 3) % binary.length;
      pixels.data[index] = binary.charCodeAt(sourceIndex);
      pixels.data[index + 1] = binary.charCodeAt((sourceIndex + 1) % binary.length);
      pixels.data[index + 2] = binary.charCodeAt((sourceIndex + 2) % binary.length);
      pixels.data[index + 3] = 255;
    }
    context.putImageData(pixels, 0, 0);
  }

  function addCell(row, value) {
    const cell = document.createElement("td");
    cell.className = "py-3 pr-3 font-mono";
    cell.textContent = String(value);
    row.appendChild(cell);
  }

  function renderChart(rows) {
    const context = chart.getContext("2d");
    const width = chart.width;
    const height = chart.height;
    const padding = { top: 34, right: 24, bottom: 52, left: 80 };
    const plotWidth = width - padding.left - padding.right;
    const plotHeight = height - padding.top - padding.bottom;
    const series = [
      { key: "encrypt_ms", label: "AES encrypt", color: "#60a5fa" },
      { key: "decrypt_ms", label: "AES decrypt", color: "#34d399" },
      { key: "hash_ms", label: "SHA-256", color: "#fbbf24" },
      { key: "sign_ms", label: "ECDSA sign", color: "#c084fc" },
      { key: "verify_ms", label: "ECDSA verify", color: "#fb7185" },
    ];
    const values = rows.flatMap((row) => series.map((item) => row[item.key])).filter((value) => value > 0);
    if (!values.length) return;
    const minLog = Math.floor(Math.log10(Math.min(...values)));
    const maxLog = Math.ceil(Math.log10(Math.max(...values)));
    const rangeLog = Math.max(maxLog - minLog, 1);
    context.clearRect(0, 0, width, height);
    context.font = "11px Segoe UI";
    context.textBaseline = "middle";
    for (let tick = 0; tick <= 4; tick += 1) {
      const y = padding.top + plotHeight * tick / 4;
      context.strokeStyle = "#334155";
      context.beginPath();
      context.moveTo(padding.left, y);
      context.lineTo(width - padding.right, y);
      context.stroke();
      const exponent = maxLog - rangeLog * tick / 4;
      context.fillStyle = "#aab5c7";
      context.fillText(`${10 ** exponent < 0.01 ? (10 ** exponent).toExponential(0) : (10 ** exponent).toFixed(3)} ms`, 5, y);
    }
    const groupWidth = plotWidth / rows.length;
    const barWidth = Math.min(20, groupWidth / (series.length + 2));
    rows.forEach((row, rowIndex) => {
      const groupStart = padding.left + groupWidth * rowIndex;
      series.forEach((item, seriesIndex) => {
        const value = row[item.key];
        if (!(value > 0)) return;
        const normalized = (Math.log10(value) - minLog) / rangeLog;
        const barHeight = Math.max(2, normalized * plotHeight);
        const x = groupStart + groupWidth / 2 + (seriesIndex - (series.length - 1) / 2) * barWidth - barWidth / 2;
        context.fillStyle = item.color;
        context.fillRect(x, padding.top + plotHeight - barHeight, barWidth - 2, barHeight);
      });
      context.fillStyle = "#d1d5db";
      context.textAlign = "center";
      context.fillText(`${row.bytes} B`, groupStart + groupWidth / 2, height - 31);
    });
    context.textAlign = "left";
    series.forEach((item, index) => {
      const x = padding.left + index * Math.min(165, plotWidth / series.length);
      context.fillStyle = item.color;
      context.fillRect(x, 12, 9, 9);
      context.fillStyle = "#d1d5db";
      context.fillText(item.label, x + 13, 17);
    });
  }

  function renderReport(report) {
    latestReport = report;
    reportDownloadButton.disabled = false;
    benchmarkBody.replaceChildren();
    report.results.forEach((result) => {
      const row = document.createElement("tr");
      [
        `${result.bytes} B`,
        result.encrypt_ms.toFixed(6),
        result.decrypt_ms.toFixed(6),
        result.hash_ms.toFixed(6),
        result.sign_ms.toFixed(6),
        result.verify_ms.toFixed(6),
        `${result.encrypt_mib_s} / ${result.decrypt_mib_s}`,
      ].forEach((value) => addCell(row, value));
      benchmarkBody.appendChild(row);
    });
    renderChart(report.results);
    showStatus(
      benchmarkStatus,
      `Report #${report.report_id} · ${new Date(report.measured_at).toLocaleString()} · ticket ${report.ticket_id || "—"} · ${report.timing_method}`,
    );
  }

  async function runPerformanceReport(ticket) {
    showStatus(benchmarkStatus, "Measuring stored encrypted ticket bytes on the admin server…");
    const headers = await getAdminHeaders();
    const data = await requestJson(
      "/admin/crypto/performance",
      {
        method: "POST",
        headers,
        body: JSON.stringify({
          ticket_id: ticket.ticket_id,
        }),
      },
      "Performance measurement failed.",
    );
    const report = { ...data.report, ticket_id: ticket.ticket_id };
    renderReport(report);
  }

  ticketForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submitButton = document.getElementById("raiseCryptoTicket");
    submitButton.disabled = true;
    showStatus(ticketStatus, "Encrypting and signing the ticket…");
    try {
      const title = document.getElementById("ticketTitle").value.trim();
      const description = document.getElementById("ticketDescription").value.trim();

      if (title.length < 3) {
        throw new Error("Ticket title must be at least 3 characters.");
      }
      if (!description) {
        throw new Error("Ticket description cannot be empty.");
      }
      const requestBody = {
        title,
        description,
      };

      const fileToAttach = selectedProofFile || (imageInput && imageInput.files && imageInput.files[0]) || null;
      if (fileToAttach) {
        const mime = getNormalizedMimeType(fileToAttach);
        if (!mime) {
          throw new Error("Choose a PNG or JPEG proof image.");
        }
        if (fileToAttach.size > 5 * 1024 * 1024) {
          throw new Error("Proof image exceeds the 5 MiB limit.");
        }
        requestBody.image_b64 = await readFileAsBase64(fileToAttach);
        requestBody.image_filename = fileToAttach.name || "proof-image.png";
        requestBody.image_mime = mime;
      }

      const headers = await getAdminHeaders();
      const data = await requestJson(
        "/admin/tickets",
        { method: "POST", headers, body: JSON.stringify(requestBody) },
        "Ticket could not be raised.",
      );
      latestTicket = data;
      latestDecryptedTicket = null;
      document.getElementById("loadedTicketPlaceholder").classList.add("hidden");
      document.getElementById("existingTicketId").value = data.ticket_id;
      document.getElementById("cryptoTicketResult").classList.remove("hidden");
      document.getElementById("decryptedTicketSection").classList.add("hidden");
      document.getElementById("cryptoTicketId").textContent = data.ticket_id;
      setLoadedTicketStatus(data.status || "OPEN");
      document.getElementById("cryptoTicketDigest").textContent = data.content_sha256;
      document.getElementById("cryptoTicketSignature").textContent = data.signature_b64;
      document.getElementById("encryptedTicketText").value = data.ciphertext_b64;
      document.getElementById("cryptoTicketMetrics").textContent =
        `AES encrypt ${data.metrics.encrypt_ms} ms · SHA-256 ${data.metrics.hash_ms} ms · ECDSA keygen ${data.metrics.key_generation_ms} ms · sign ${data.metrics.sign_ms} ms · verify ${data.metrics.verify_ms} ms`;
      const imageSection = document.getElementById("encryptedImageSection");
      imageSection.classList.toggle("hidden", !data.image_filename);
      reportButton.disabled = false;
      clearProofImage();
      await loadTicketList();
      showStatus(ticketStatus, `Ticket raised and encrypted · ${data.ticket_id}`);
      try {
        await runPerformanceReport(data);
      } catch (error) {
        showStatus(benchmarkStatus, `Ticket raised; performance report failed: ${error.message}`, true);
      }
    } catch (error) {
      showStatus(ticketStatus, `Ticket could not be raised: ${error.message}`, true);
    } finally {
      submitButton.disabled = false;
    }
  });

  document.getElementById("loadCryptoTicket").addEventListener("click", async () => {
  const ticketId = document.getElementById("existingTicketId").value.trim();
  if (!ticketId) {
    showStatus(ticketStatus, "Enter a ticket ID to retrieve.", true);
    return;
  }
  const button = document.getElementById("loadCryptoTicket");
  button.disabled = true;
  showStatus(ticketStatus, "Loading encrypted ticket metadata…");
  try {
    const headers = await getAdminHeaders();
    const data = await requestJson(
      `/admin/tickets/${encodeURIComponent(ticketId)}`,
      { headers },
      "Ticket could not be loaded.",
    );
    latestTicket = data;
    latestDecryptedTicket = null;
    latestReport = null;
    document.getElementById("loadedTicketPlaceholder").classList.add("hidden");
    document.getElementById("cryptoTicketResult").classList.remove("hidden");
    document.getElementById("decryptedTicketSection").classList.add("hidden");
    document.getElementById("cryptoTicketId").textContent = data.ticket_id;
    setLoadedTicketStatus(data.status);
    document.getElementById("cryptoTicketDigest").textContent = data.content_sha256;
    document.getElementById("cryptoTicketSignature").textContent = data.signature_b64;
    document.getElementById("encryptedTicketText").value = data.ciphertext_b64;
    document.getElementById("cryptoTicketMetrics").textContent =
      `Original ticket operations · AES encrypt ${data.metrics.encrypt_ms} ms · SHA-256 ${data.metrics.hash_ms} ms · ECDSA sign ${data.metrics.sign_ms} ms · verify ${data.metrics.verify_ms} ms`;
    document.getElementById("encryptedImageSection").classList.toggle("hidden", !data.image_attached);
    reportButton.disabled = true;
    reportDownloadButton.disabled = true;
    showStatus(ticketStatus, `Encrypted ticket loaded · ${data.ticket_id}.`);
  } catch (error) {
    showStatus(ticketStatus, `Ticket could not be loaded: ${error.message}`, true);
  } finally {
    button.disabled = false;
  }
  });

  document.getElementById("decryptCryptoTicket").addEventListener("click", async () => {
  if (!latestTicket) return;
    const button = document.getElementById("decryptCryptoTicket");
    button.disabled = true;
    showStatus(ticketStatus, "Verifying the ticket signature and decrypting…");
    try {
      const headers = await getAdminHeaders();
      const data = await requestJson(
        `/admin/tickets/${encodeURIComponent(latestTicket.ticket_id)}/decrypt`,
        {
          method: "POST",
          headers,
        },
        "Ticket decryption failed.",
      );
      latestDecryptedTicket = data;
      document.getElementById("ticketDescription").value = data.description;
      reportButton.disabled = false;
      document.getElementById("decryptedTicketText").textContent = data.description;
      renderAdminMessages(data.messages || []);
      setLoadedTicketStatus(data.status || latestTicket.status || "OPEN");
      document.getElementById("decryptCryptoMetrics").textContent =
        `ECDSA signature verify ${data.performance.signature_verify_ms} ms · AES-256-GCM decrypt ${data.performance.decrypt_ms} ms`;
      const imageSection = document.getElementById("decryptedImageSection");
      if (decryptedImageUrl) URL.revokeObjectURL(decryptedImageUrl);
      const metaEl = document.getElementById("decryptedImageMeta");
      if (data.image_b64) {
        const imageBlob = base64ToBlob(data.image_b64, data.image_mime);
        decryptedImageUrl = URL.createObjectURL(imageBlob);
        const image = document.getElementById("decryptedTicketImage");
        image.src = decryptedImageUrl;
        image.dataset.filename = data.image_filename || "decrypted-proof-image";
        if (metaEl) {
          metaEl.textContent = `File: ${data.image_filename || "proof-image"} · MIME: ${data.image_mime || "application/octet-stream"} · Size: ${(imageBlob.size / 1024).toFixed(1)} KiB`;
        }
        imageSection.classList.remove("hidden");
        imageSection.style.display = "block";
      } else {
        if (metaEl) metaEl.textContent = "";
        imageSection.classList.add("hidden");
        imageSection.style.display = "";
      }
      document.getElementById("decryptedTicketSection").classList.remove("hidden");
      showStatus(ticketStatus, "Signature verified and ticket decrypted.");
    } catch (error) {
      showStatus(ticketStatus, `Ticket decryption failed: ${error.message}`, true);
    } finally {
      button.disabled = false;
    }
  });

  document.getElementById("updateTicketStatus").addEventListener("click", async () => {
    if (!latestTicket) return;
    const button = document.getElementById("updateTicketStatus");
    button.disabled = true;
    try {
      const headers = await getAdminHeaders();
      const status = document.getElementById("ticketStatusSelect").value;
      const data = await requestJson(
        `/admin/tickets/${encodeURIComponent(latestTicket.ticket_id)}/status`,
        { method: "PATCH", headers, body: JSON.stringify({ status }) },
        "Ticket status could not be updated.",
      );
      latestTicket.status = data.status;
      setLoadedTicketStatus(data.status);
      showStatus(ticketStatus, `Ticket status updated to ${data.status.replaceAll("_", " ")}.`);
      await loadTicketList();
    } catch (error) {
      showStatus(ticketStatus, `Ticket status update failed: ${error.message}`, true);
    } finally {
      button.disabled = false;
    }
  });

  document.getElementById("sendAdminTicketReply").addEventListener("click", async () => {
    if (!latestTicket) return;
    const messageInput = document.getElementById("adminTicketReply");
    const message = messageInput.value.trim();
    if (!message) {
      showStatus(ticketStatus, "Enter a reply before sending.", true);
      return;
    }
    const button = document.getElementById("sendAdminTicketReply");
    button.disabled = true;
    try {
      const headers = await getAdminHeaders();
      const data = await requestJson(
        `/admin/tickets/${encodeURIComponent(latestTicket.ticket_id)}/reply`,
        { method: "POST", headers, body: JSON.stringify({ message }) },
        "Reply could not be saved.",
      );
      latestDecryptedTicket = latestDecryptedTicket || { messages: [] };
      latestDecryptedTicket.messages = [...(latestDecryptedTicket.messages || []), data.reply];
      renderAdminMessages(latestDecryptedTicket.messages);
      const refreshedTicket = await requestJson(
        `/admin/tickets/${encodeURIComponent(latestTicket.ticket_id)}`,
        { headers },
        "Reply was saved, but refreshed ticket metadata could not be loaded.",
      );
      latestTicket = refreshedTicket;
      document.getElementById("cryptoTicketDigest").textContent = refreshedTicket.content_sha256;
      document.getElementById("cryptoTicketSignature").textContent = refreshedTicket.signature_b64;
      document.getElementById("encryptedTicketText").value = refreshedTicket.ciphertext_b64;
      setLoadedTicketStatus(data.status);
      messageInput.value = "";
      showStatus(ticketStatus, "Reply encrypted and saved for the customer.");
      try {
        await runPerformanceReport(refreshedTicket);
      } catch (error) {
        showStatus(benchmarkStatus, `Reply saved; updated performance report failed: ${error.message}`, true);
      }
    } catch (error) {
      showStatus(ticketStatus, `Reply failed: ${error.message}`, true);
    } finally {
      button.disabled = false;
    }
  });

  reportButton.addEventListener("click", async () => {
    if (!latestTicket) return;
    reportButton.disabled = true;
    try {
      await runPerformanceReport(latestTicket);
    } catch (error) {
      showStatus(benchmarkStatus, `Performance report failed: ${error.message}`, true);
    } finally {
      reportButton.disabled = false;
    }
  });

  document.getElementById("downloadEncryptedPackage").addEventListener("click", async () => {
    if (!latestTicket) return;
    const button = document.getElementById("downloadEncryptedPackage");
    button.disabled = true;
    try {
      const ticket = latestTicket;
      const canvas = document.createElement("canvas");
      canvas.width = 256;
      canvas.height = 256;
      renderNoiseImage(ticket.ciphertext_b64, canvas);
      const blob = await createEncryptedPng(
        canvas,
        ticket.encryption_package
      );
      downloadBlob(
        blob,
        `ticket-${ticket.ticket_id}-encrypted.png`
      );
    } catch (error) {
      showStatus(
        ticketStatus,
        `Encrypted PNG download failed: ${error.message}`,
        true
      );
    } finally {
      button.disabled = false;
    }
  });

  document.getElementById("downloadDecryptedImage").addEventListener("click", () => {
    if (!latestDecryptedTicket?.image_b64) return;
    try {
      const ticket = latestDecryptedTicket;
      downloadBlob(
        base64ToBlob(
          ticket.image_b64,
          ticket.image_mime || "application/octet-stream"
        ),
        ticket.image_filename || "decrypted-proof-image"
      );
    } catch (error) {
      showStatus(
        ticketStatus,
        `Image download failed: ${error.message}`,
        true
      );
    }
  });

  reportDownloadButton.addEventListener("click", () => {
    if (!latestReport) return;
    downloadBlob(
      new Blob([JSON.stringify(latestReport, null, 2)], { type: "application/json" }),
      `caissaminds-ticket-performance-${latestReport.report_id}.json`,
    );
  });

  simulationButton.addEventListener("click", async () => {
    simulationButton.disabled = true;
    showStatus(simulationStatus, "Generating offline packets and evaluating detectors…");
    try {
      const headers = await getAdminHeaders();
      latestSimulation = await requestJson(
        "/admin/simulations/run",
        {
          method: "POST",
          headers,
          body: JSON.stringify({
            scenario: document.getElementById("simulationScenario").value,
            moves: document.getElementById("simulationMoves").value,
          }),
        },
        "Simulation failed.",
      );
      simulationDownloadButton.disabled = false;
      const detections = latestSimulation.detector_results;
      showStatus(
        simulationStatus,
        `${latestSimulation.scenario}: ${latestSimulation.packets_generated} packets · ${latestSimulation.operation_ms} ms · replay blocks ${detections.replay_blocks}, brute-force blocks ${detections.brute_force_blocks}, port-scan alerts ${detections.port_scan_alerts}${latestSimulation.invalid_move ? ` · rejected move ${latestSimulation.invalid_move}` : ""}`,
      );
    } catch (error) {
      showStatus(simulationStatus, `Simulation failed: ${error.message}`, true);
    } finally {
      simulationButton.disabled = false;
    }
  });

  simulationDownloadButton.addEventListener("click", () => {
    if (!latestSimulation) return;
    downloadBlob(
      base64ToBlob(latestSimulation.pcap_b64, "application/vnd.tcpdump.pcap"),
      latestSimulation.pcap_filename,
    );
  });

  // ----------------------------------------------------------------
  // Ticket List Logic — XSS-safe (textContent only, never innerHTML)
  // ----------------------------------------------------------------
  const ticketTableBody = document.getElementById("ticketListTableBody");
  const refreshTicketsBtn = document.getElementById("refreshTicketList");

  async function loadTicketList() {
    if (!ticketTableBody) return;
    try {
      if (!(localStorage.getItem("admin_token") || sessionStorage.getItem("admin_token"))) {
        ticketTableBody.replaceChildren();
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.className = "py-3 text-text-muted";
        td.colSpan = 3;
        td.textContent = "Sign in to load encrypted tickets.";
        tr.appendChild(td);
        ticketTableBody.appendChild(tr);
        return;
      }
      if (refreshTicketsBtn) {
        refreshTicketsBtn.disabled = true;
        refreshTicketsBtn.textContent = "Loading…";
      }
      const headers = await getAdminHeaders();
      const data = await requestJson(
        "/admin/crypto/tickets",
        { headers },
        "Could not load ticket list."
      );
      ticketTableBody.replaceChildren();

      if (!data.tickets || data.tickets.length === 0) {
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.className = "py-3 text-text-muted";
        td.colSpan = 3;
        td.textContent = "No encrypted tickets stored yet.";
        tr.appendChild(td);
        ticketTableBody.appendChild(tr);
        return;
      }

      data.tickets.forEach(function(t) {
        const tr = document.createElement("tr");

        const tdId = document.createElement("td");
        tdId.className = "py-2 pr-3 font-mono text-text-primary text-[11px] truncate max-w-[140px]";
        tdId.textContent = t.id;
        tdId.title = t.id;
        tr.appendChild(tdId);

        const tdDate = document.createElement("td");
        tdDate.className = "py-2 pr-3 text-text-secondary text-[11px]";
        const createdAt = t.created_at ? new Date(t.created_at) : null;
        tdDate.textContent = createdAt && !Number.isNaN(createdAt.getTime())
          ? createdAt.toISOString().replace("T", " ").slice(0, 19)
          : "Unknown";
        tr.appendChild(tdDate);

        const tdAction = document.createElement("td");
        tdAction.className = "py-2 text-right";
        const selectBtn = document.createElement("button");
        selectBtn.type = "button";
        selectBtn.className = "px-2 py-0.5 bg-bg-secondary hover:bg-bg-hover border border-border-color rounded text-[11px] text-text-primary transition-colors";
        selectBtn.textContent = "Select";
        selectBtn.addEventListener("click", function() {
          const idInput = document.getElementById("existingTicketId");
          if (idInput) {
            idInput.value = t.id;
            const loadBtn = document.getElementById("loadCryptoTicket");
            if (loadBtn) loadBtn.click();
          }
        });
        tdAction.appendChild(selectBtn);
        tr.appendChild(tdAction);

        ticketTableBody.appendChild(tr);
      });
    } catch (err) {
      if (ticketTableBody) {
        ticketTableBody.replaceChildren();
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.className = "py-3 text-red-400";
        td.colSpan = 3;
        td.textContent = "Error loading tickets: " + String(err.message || err);
        tr.appendChild(td);
        ticketTableBody.appendChild(tr);
      }
    } finally {
      if (refreshTicketsBtn) {
        refreshTicketsBtn.disabled = false;
        refreshTicketsBtn.textContent = "Refresh List";
      }
    }
  }

  if (refreshTicketsBtn) {
    refreshTicketsBtn.addEventListener("click", loadTicketList);
  }

  // Admin login occurs on a separate page; retry when returning to the dashboard.
  loadTicketList();
  window.addEventListener("focus", loadTicketList);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) loadTicketList();
  });

})();

