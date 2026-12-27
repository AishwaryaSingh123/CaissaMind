const PBKDF2_ITERATIONS = 310000;
const AES_GCM = { name: "AES-GCM", length: 256 };
const encoder = new TextEncoder();
const decoder = new TextDecoder();
const isAdminView = window.location.pathname.endsWith("/admin.html");
const BASE_PATH = window.location.pathname.startsWith("/crypto-lab/") ? "/crypto-lab" : "";
const roomInput = document.getElementById("roomId");
const passphraseInput = document.getElementById("passphrase");
const inbox = document.getElementById("inbox");
let packetKeyPair;
let signatureKeyPair;
let latestHmac;
let senderId;
let sequence = 0;
let latestSignature;
let latestPublicKey;
let localTextCipher;
let localImageCipher;
let localImageName = "board.png";
let localImageType = "image/png";
let benchmarkData = [];

function bytesToBase64(bytes) {
  let binary = "";
  const chunkSize = 0x8000;
  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + chunkSize));
  }
  return btoa(binary);
}

function base64ToBytes(value) {
  const binary = atob(value);
  return Uint8Array.from(binary, (character) => character.charCodeAt(0));
}

function randomBytes(length) {
  const bytes = new Uint8Array(length);
  // Web Crypto limits each getRandomValues call to 65,536 bytes.
  for (let offset = 0; offset < bytes.length; offset += 65_536) {
    crypto.getRandomValues(bytes.subarray(offset, Math.min(offset + 65_536, bytes.length)));
  }
  return bytes;
}

function bytesToHex(bytes) {
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function canonicalize(value) {
  if (Array.isArray(value)) return `[${value.map(canonicalize).join(",")}]`;
  if (value && typeof value === "object") {
    return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${canonicalize(value[key])}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

function setResult(element, message, kind = "") {
  element.textContent = message;
  element.classList.remove("success", "error");
  if (kind) element.classList.add(kind);
}

function requirePassphrase() {
  const passphrase = passphraseInput.value;
  if (!passphrase) throw new Error("Enter the shared passphrase first.");
  return passphrase;
}

async function deriveAesKey(passphrase, salt) {
  const material = await crypto.subtle.importKey(
    "raw",
    encoder.encode(passphrase),
    "PBKDF2",
    false,
    ["deriveKey"]
  );
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", salt, iterations: PBKDF2_ITERATIONS, hash: "SHA-256" },
    material,
    AES_GCM,
    false,
    ["encrypt", "decrypt"]
  );
}

async function encryptWithPassphrase(bytes, passphrase, additionalData) {
  const salt = randomBytes(16);
  const iv = randomBytes(12);
  const keyStarted = performance.now();
  const key = await deriveAesKey(passphrase, salt);
  const keyDerivationMs = performance.now() - keyStarted;
  const started = performance.now();
  const ciphertext = new Uint8Array(await crypto.subtle.encrypt(
    { name: "AES-GCM", iv, additionalData, tagLength: 128 },
    key,
    bytes
  ));
  return {
    salt,
    iv,
    ciphertext,
    key,
    keyDerivationMs,
    elapsedMs: performance.now() - started,
  };
}

async function decryptWithPassphrase(cipher, passphrase, additionalData) {
  const keyStarted = performance.now();
  const key = await deriveAesKey(passphrase, cipher.salt);
  const keyDerivationMs = performance.now() - keyStarted;
  const started = performance.now();
  const plaintext = await crypto.subtle.decrypt(
    { name: "AES-GCM", iv: cipher.iv, additionalData, tagLength: 128 },
    key,
    cipher.ciphertext
  );
  return { plaintext: new Uint8Array(plaintext), keyDerivationMs, elapsedMs: performance.now() - started };
}

function getRoomId() {
  const roomId = roomInput.value.trim();
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(roomId)) {
    throw new Error("Room code must use only letters, numbers, underscores, or hyphens.");
  }
  return roomId;
}

function setNoise(canvas, ciphertext) {
  const bytes = ciphertext instanceof Uint8Array ? ciphertext : new Uint8Array(ciphertext);
  const width = Math.min(256, Math.max(32, Math.ceil(Math.sqrt(bytes.length / 4))));
  const height = Math.min(256, Math.max(32, Math.ceil(bytes.length / (width * 4))));
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d");
  const image = context.createImageData(width, height);
  for (let pixel = 0; pixel < width * height; pixel += 1) {
    const byte = bytes[pixel % Math.max(bytes.length, 1)] || 0;
    const index = pixel * 4;
    image.data[index] = byte;
    image.data[index + 1] = bytes[(pixel * 3 + 1) % Math.max(bytes.length, 1)] || 0;
    image.data[index + 2] = bytes[(pixel * 7 + 2) % Math.max(bytes.length, 1)] || 0;
    image.data[index + 3] = 255;
  }
  context.putImageData(image, 0, 0);
}

async function initializeIdentity() {
  senderId = `entity-${crypto.randomUUID()}`;
  const packetKeyStarted = performance.now();
  packetKeyPair = await crypto.subtle.generateKey(
    { name: "ECDSA", namedCurve: "P-256" },
    true,
    ["sign", "verify"]
  );
  const packetKeyGenerationMs = performance.now() - packetKeyStarted;
  const signatureKeyStarted = performance.now();
  signatureKeyPair = await crypto.subtle.generateKey(
    { name: "ECDSA", namedCurve: "P-256" },
    true,
    ["sign", "verify"]
  );
  const signatureKeyGenerationMs = performance.now() - signatureKeyStarted;
  const publicKeyBytes = new Uint8Array(await crypto.subtle.exportKey("spki", packetKeyPair.publicKey));
  document.getElementById("entityBadge").textContent =
    `${senderId.slice(0, 21)} · P-256 keygen ${packetKeyGenerationMs.toFixed(3)} ms`;
  document.getElementById("signatureTiming").textContent =
    `ECDSA P-256 key generation: ${signatureKeyGenerationMs.toFixed(3)} ms.`;
  latestPublicKey = publicKeyBytes;
}

async function makeEnvelope(kind, bytes, filename = "", mimeType = "application/octet-stream") {
  const roomId = getRoomId();
  const metadata = {
    room_id: roomId,
    sender_id: senderId,
    sequence: sequence + 1,
    timestamp_ms: Date.now(),
    nonce: bytesToHex(randomBytes(16)),
    kind,
  };
  const aad = encoder.encode(canonicalize(metadata));
  const encrypted = await encryptWithPassphrase(bytes, requirePassphrase(), aad);
  const envelope = {
    ...metadata,
    salt: bytesToBase64(encrypted.salt),
    iv: bytesToBase64(encrypted.iv),
    ciphertext: bytesToBase64(encrypted.ciphertext),
    filename,
    mime_type: mimeType,
    public_key: bytesToBase64(latestPublicKey),
  };
  const signStarted = performance.now();
  const signature = new Uint8Array(await crypto.subtle.sign(
    { name: "ECDSA", hash: "SHA-256" },
    packetKeyPair.privateKey,
    encoder.encode(canonicalize(envelope))
  ));
  const signatureMs = performance.now() - signStarted;
  envelope.signature = bytesToBase64(signature);
  return {
    envelope,
    keyDerivationMs: encrypted.keyDerivationMs,
    encryptMs: encrypted.elapsedMs,
    signatureMs,
  };
}

async function sendEnvelope(kind, bytes, filename = "", mimeType = "application/octet-stream") {
  const { envelope, keyDerivationMs, encryptMs, signatureMs } = await makeEnvelope(kind, bytes, filename, mimeType);
  const response = await fetch(`${BASE_PATH}/api/messages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(envelope),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.detail || `Relay rejected packet (${response.status}).`);
  sequence = envelope.sequence;
  return { result, envelope, keyDerivationMs, encryptMs, signatureMs };
}

function renderMessage(message) {
  const card = document.createElement("article");
  card.className = "message-card";
  const head = document.createElement("div");
  head.className = "message-head";
  const title = document.createElement("strong");
  title.textContent = `${message.kind.toUpperCase()} · ${message.filename || `Move ${message.sequence}`}`;
  const verified = document.createElement("span");
  verified.className = "pill";
  verified.textContent = "Relay signature verified";
  head.append(title, verified);

  const meta = document.createElement("div");
  meta.className = "message-meta";
  meta.textContent = `Room ${message.room_id} · ${message.sender_id} · sequence ${message.sequence} · ${new Date(message.timestamp_ms).toLocaleString()} · nonce ${message.nonce}`;

  const ciphertext = document.createElement("div");
  ciphertext.className = "message-cipher";
  ciphertext.textContent = message.ciphertext;
  card.append(head, meta, ciphertext);

  if (message.kind === "image") {
    const noiseTitle = document.createElement("p");
    noiseTitle.className = "hint";
    noiseTitle.textContent = "Admin-side ciphertext visualization (random-looking encrypted bytes):";
    const noise = document.createElement("canvas");
    noise.className = "noise-canvas";
    setNoise(noise, base64ToBytes(message.ciphertext));
    card.append(noiseTitle, noise);
  }

  const actions = document.createElement("div");
  actions.className = "message-actions";
  const decryptButton = document.createElement("button");
  decryptButton.className = "button secondary";
  decryptButton.textContent = "Decrypt as recipient";
  const output = document.createElement("div");
  output.className = "message-output";
  decryptButton.addEventListener("click", async () => {
    decryptButton.disabled = true;
    try {
      const metadata = {
        room_id: message.room_id,
        sender_id: message.sender_id,
        sequence: message.sequence,
        timestamp_ms: message.timestamp_ms,
        nonce: message.nonce,
        kind: message.kind,
      };
      const keyStarted = performance.now();
      const key = await deriveAesKey(requirePassphrase(), base64ToBytes(message.salt));
      const keyDerivationMs = performance.now() - keyStarted;
      const started = performance.now();
      const plaintext = await crypto.subtle.decrypt(
        {
          name: "AES-GCM",
          iv: base64ToBytes(message.iv),
          additionalData: encoder.encode(canonicalize(metadata)),
          tagLength: 128,
        },
        key,
        base64ToBytes(message.ciphertext)
      );
      const elapsed = (performance.now() - started).toFixed(3);
      output.replaceChildren();
      if (message.kind === "image") {
        const image = document.createElement("img");
        image.className = "image-preview";
        image.alt = `Decrypted ${message.filename || "chess image"}`;
        image.src = URL.createObjectURL(new Blob([plaintext], { type: message.mime_type }));
        output.append(image);
      } else {
        const plain = document.createElement("pre");
        plain.className = "result success";
        plain.textContent = decoder.decode(plaintext);
        output.append(plain);
      }
      const timing = document.createElement("p");
      timing.className = "hint";
      timing.textContent = `PBKDF2-SHA-256 key derivation: ${keyDerivationMs.toFixed(3)} ms · AES-GCM authenticated decryption: ${elapsed} ms.`;
      output.append(timing);
    } catch (error) {
      const text = document.createElement("p");
      text.className = "result error";
      text.textContent = `Could not decrypt/authenticate. Check the passphrase; modified ciphertext is rejected. ${error.message}`;
      output.replaceChildren(text);
    } finally {
      decryptButton.disabled = false;
    }
  });
  actions.append(decryptButton);
  card.append(actions, output);
  return card;
}

async function refreshInbox() {
  const response = await fetch(`${BASE_PATH}/api/messages?room_id=${encodeURIComponent(getRoomId())}`);
  const result = await response.json();
  if (!response.ok) throw new Error(result.detail || "Could not load inbox.");
  inbox.replaceChildren();
  if (!result.messages.length) {
    const empty = document.createElement("p");
    empty.className = "muted";
    empty.textContent = "No encrypted items in this room yet. Send a move, text, or image from the player view.";
    inbox.append(empty);
    return;
  }
  for (const message of result.messages) inbox.append(renderMessage(message));
}

function drawMetricsChart(data) {
  const canvas = document.getElementById("metricsChart");
  const context = canvas.getContext("2d");
  context.clearRect(0, 0, canvas.width, canvas.height);
  const bars = [
    { label: "Diffusion bits", value: data.diffusion_bit_percent, color: "#60a5fa" },
    { label: "Key confusion bits", value: data.confusion_key_bit_percent, color: "#c084fc" },
    { label: "Diffusion chars", value: data.diffusion_char_percent, color: "#34d399" },
    { label: "Key confusion chars", value: data.confusion_key_char_percent, color: "#fbbf24" },
  ];
  const left = 165;
  const chartWidth = canvas.width - left - 40;
  const rowHeight = 42;
  context.font = "14px Segoe UI";
  context.textBaseline = "middle";
  context.strokeStyle = "#64748b";
  context.setLineDash([5, 5]);
  const idealX = left + chartWidth * 0.5;
  context.beginPath();
  context.moveTo(idealX, 15);
  context.lineTo(idealX, 205);
  context.stroke();
  context.setLineDash([]);
  context.fillStyle = "#cbd5e1";
  context.fillText("50% bit-level reference", idealX + 6, 14);
  bars.forEach((bar, index) => {
    const y = 55 + index * rowHeight;
    context.fillStyle = "#cbd5e1";
    context.fillText(bar.label, 12, y + 10);
    context.fillStyle = bar.color;
    context.fillRect(left, y, chartWidth * Math.min(bar.value, 100) / 100, 20);
    context.fillStyle = "#e2e8f0";
    context.fillText(`${bar.value}%`, left + chartWidth * Math.min(bar.value, 100) / 100 + 8, y + 10);
  });
}

function drawPerformanceChart(data) {
  const canvas = document.getElementById("performanceChart");
  const context = canvas.getContext("2d");
  context.clearRect(0, 0, canvas.width, canvas.height);
  if (!data.length) return;
  const padding = { left: 62, right: 24, top: 24, bottom: 46 };
  const width = canvas.width - padding.left - padding.right;
  const height = canvas.height - padding.top - padding.bottom;
  const maxMs = Math.max(...data.flatMap((row) => [row.encrypt_ms, row.decrypt_ms]), 0.001);
  context.strokeStyle = "#334155";
  context.lineWidth = 1;
  for (let tick = 0; tick <= 4; tick += 1) {
    const y = padding.top + height * tick / 4;
    context.beginPath();
    context.moveTo(padding.left, y);
    context.lineTo(canvas.width - padding.right, y);
    context.stroke();
    context.fillStyle = "#94a3b8";
    context.font = "12px Segoe UI";
    context.fillText(`${(maxMs * (4 - tick) / 4).toFixed(2)} ms`, 5, y + 4);
  }
  const series = [
    { property: "encrypt_ms", color: "#60a5fa", name: "Encrypt" },
    { property: "decrypt_ms", color: "#34d399", name: "Decrypt" },
  ];
  series.forEach((line) => {
    context.strokeStyle = line.color;
    context.fillStyle = line.color;
    context.lineWidth = 3;
    context.beginPath();
    data.forEach((row, index) => {
      const x = padding.left + width * (data.length === 1 ? 0.5 : index / (data.length - 1));
      const y = padding.top + height * (1 - row[line.property] / maxMs);
      if (index === 0) context.moveTo(x, y);
      else context.lineTo(x, y);
      context.fillText(`${line.name}`, x - 20, canvas.height - 13 + (line.name === "Decrypt" ? 0 : -14));
      context.fillRect(x - 3, y - 3, 6, 6);
    });
    context.stroke();
  });
  data.forEach((row, index) => {
    const x = padding.left + width * (data.length === 1 ? 0.5 : index / (data.length - 1));
    context.fillStyle = "#cbd5e1";
    context.font = "11px Segoe UI";
    context.fillText(`${row.bytes} B`, x - 18, canvas.height - 31);
  });
}

function median(values) {
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}

async function runBrowserBenchmark() {
  const resultsNode = document.getElementById("benchmarkResults");
  resultsNode.textContent = "Benchmark running…";
  const rawKey = randomBytes(32);
  const key = await crypto.subtle.importKey("raw", rawKey, AES_GCM, false, ["encrypt", "decrypt"]);
  const sizes = [
    { bytes: 64, batch: 8192 },
    { bytes: 1024, batch: 4096 },
    { bytes: 16384, batch: 512 },
    { bytes: 262144, batch: 32 },
  ];
  benchmarkData = [];
  for (const { bytes: size, batch } of sizes) {
    // Benchmark input does not need to be random; avoid the Web Crypto
    // getRandomValues 65,536-byte-per-call limit for larger payloads.
    const plaintext = new Uint8Array(size);
    for (let index = 0; index < plaintext.length; index += 1) plaintext[index] = index & 0xff;
    const encTimes = [];
    const decTimes = [];
    for (let sample = 0; sample < 5; sample += 1) {
      // Use a unique IV for every encryption under this key. Prepare them
      // outside the timed loop so RNG setup does not skew AES measurements.
      const ivs = Array.from({ length: batch }, () => randomBytes(12));
      const encryptedSamples = new Array(batch);
      const startEnc = performance.now();
      for (let index = 0; index < batch; index += 1) {
        encryptedSamples[index] = await crypto.subtle.encrypt({ name: "AES-GCM", iv: ivs[index] }, key, plaintext);
      }
      encTimes.push((performance.now() - startEnc) / batch);
      const startDec = performance.now();
      for (let index = 0; index < batch; index += 1) {
        const restored = await crypto.subtle.decrypt({ name: "AES-GCM", iv: ivs[index] }, key, encryptedSamples[index]);
        if (restored.byteLength !== plaintext.length) throw new Error("Benchmark round-trip mismatch.");
      }
      decTimes.push((performance.now() - startDec) / batch);
    }
    const encryptMs = median(encTimes);
    const decryptMs = median(decTimes);
    benchmarkData.push({
      bytes: size,
      encrypt_ms: encryptMs,
      decrypt_ms: decryptMs,
      encrypt_mbps: encryptMs ? size / (1024 * 1024) / (encryptMs / 1000) : 0,
      decrypt_mbps: decryptMs ? size / (1024 * 1024) / (decryptMs / 1000) : 0,
    });
  }
  const table = document.createElement("table");
  const header = document.createElement("tr");
  for (const label of ["Input bytes", "Encrypt ms/op", "Decrypt ms/op", "Enc MB/s", "Dec MB/s"]) {
    const cell = document.createElement("th");
    cell.textContent = label;
    header.append(cell);
  }
  table.append(header);
  for (const row of benchmarkData) {
    const tr = document.createElement("tr");
    for (const value of [
      row.bytes,
      row.encrypt_ms.toFixed(4),
      row.decrypt_ms.toFixed(4),
      row.encrypt_mbps.toFixed(2),
      row.decrypt_mbps.toFixed(2),
    ]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      tr.append(cell);
    }
    table.append(tr);
  }
  resultsNode.replaceChildren(table);
  drawPerformanceChart(benchmarkData);
}

function enableTabs() {
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab, .tab-panel").forEach((element) => element.classList.remove("active"));
      tab.classList.add("active");
      document.getElementById(tab.dataset.tab).classList.add("active");
    });
  });
}

async function initialize() {
  const title = document.getElementById("viewTitle");
  const description = document.getElementById("viewDescription");
  const playerLink = document.getElementById("playerLink");
  const adminLink = document.getElementById("adminLink");
  if (isAdminView) {
    title.textContent = "Admin monitor";
    description.textContent = "Inspect signed ciphertext packets and noisy encrypted images. Nothing in this view contains the recipient passphrase.";
    adminLink.classList.add("active");
    document.getElementById("sendSection").hidden = true;
  } else {
    playerLink.classList.add("active");
  }

  enableTabs();
  await initializeIdentity();

  try {
    const health = await fetch(`${BASE_PATH}/api/health`);
    if (!health.ok) throw new Error("relay unavailable");
    document.getElementById("healthStatus").textContent = "Local ciphertext relay ready";
  } catch {
    document.getElementById("healthStatus").textContent = "Local relay unavailable";
    document.querySelector(".status-dot").classList.add("offline");
  }

  document.getElementById("sendTextButton").addEventListener("click", async () => {
    const output = document.getElementById("sendResult");
    try {
      const text = document.getElementById("sendText").value;
      const { result, envelope, keyDerivationMs, encryptMs, signatureMs } = await sendEnvelope("text", encoder.encode(text), "", "text/plain;charset=utf-8");
      setResult(output, `Plaintext stayed in this browser: ${text}\nCiphertext (Base64): ${envelope.ciphertext}\nSequence ${envelope.sequence}, timestamp ${new Date(envelope.timestamp_ms).toISOString()}, nonce ${envelope.nonce}\nECDSA verified by relay in ${result.signature_verify_ms} ms\nPBKDF2 key derivation: ${keyDerivationMs.toFixed(3)} ms · AES-GCM encryption: ${encryptMs.toFixed(3)} ms · ECDSA signing: ${signatureMs.toFixed(3)} ms`, "success");
      await refreshInbox();
    } catch (error) {
      setResult(output, error.message, "error");
    }
  });

  document.getElementById("sendMoveButton").addEventListener("click", async () => {
    const output = document.getElementById("sendResult");
    try {
      const move = document.getElementById("moveText").value.trim();
      if (!move) throw new Error("Enter a chess move first.");
      const payload = JSON.stringify({ move, game: "chess", room_id: getRoomId() });
      const { result, envelope, keyDerivationMs, encryptMs, signatureMs } = await sendEnvelope("move", encoder.encode(payload), "", "application/json");
      setResult(output, `Chess move plaintext: ${payload}\nAES-GCM ciphertext (Base64): ${envelope.ciphertext}\nTimestamp: ${new Date(envelope.timestamp_ms).toISOString()}\nSequence: ${envelope.sequence} · nonce: ${envelope.nonce}\nECDSA verified by relay in ${result.signature_verify_ms} ms\nPBKDF2 key derivation: ${keyDerivationMs.toFixed(3)} ms · AES-GCM encryption: ${encryptMs.toFixed(3)} ms · ECDSA signing: ${signatureMs.toFixed(3)} ms`, "success");
      await refreshInbox();
    } catch (error) {
      setResult(output, error.message, "error");
    }
  });

  document.getElementById("sendImageInput").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    const output = document.getElementById("sendResult");
    try {
      if (file.size > 4 * 1024 * 1024) throw new Error("Choose an image smaller than 4 MiB.");
      const { result, envelope, keyDerivationMs, encryptMs, signatureMs } = await sendEnvelope(
        "image",
        new Uint8Array(await file.arrayBuffer()),
        file.name,
        file.type || "application/octet-stream"
      );
      setResult(output, `Image ${file.name} encrypted in this browser.\nPlain image bytes: ${file.size}\nCiphertext bytes: ${base64ToBytes(envelope.ciphertext).length}\nECDSA verified by relay in ${result.signature_verify_ms} ms\nPBKDF2 key derivation: ${keyDerivationMs.toFixed(3)} ms · AES-GCM encryption: ${encryptMs.toFixed(3)} ms · ECDSA signing: ${signatureMs.toFixed(3)} ms\nOnly ciphertext, salt, IV, nonce, timestamp, and public-key signature were sent to the relay.`, "success");
      await refreshInbox();
    } catch (error) {
      setResult(output, error.message, "error");
    } finally {
      event.target.value = "";
    }
  });

  document.getElementById("refreshButton").addEventListener("click", async () => {
    try {
      await refreshInbox();
    } catch (error) {
      inbox.textContent = error.message;
    }
  });

  document.getElementById("encryptTextButton").addEventListener("click", async () => {
    const output = document.getElementById("textCiphertext");
    const timing = document.getElementById("textCryptoTiming");
    try {
      const plaintext = encoder.encode(document.getElementById("cryptoPlaintext").value);
      const encrypted = await encryptWithPassphrase(plaintext, requirePassphrase(), encoder.encode("local-text-demo"));
      localTextCipher = {
        salt: encrypted.salt,
        iv: encrypted.iv,
        ciphertext: encrypted.ciphertext,
      };
      output.value = bytesToBase64(encrypted.ciphertext);
      timing.textContent = `PBKDF2-SHA-256 key derivation: ${encrypted.keyDerivationMs.toFixed(3)} ms · AES-256-GCM encryption: ${encrypted.elapsedMs.toFixed(3)} ms. Ciphertext is Base64 encoded; salt and IV stay in this page session for decryption.`;
      document.getElementById("textDecrypted").value = "";
    } catch (error) {
      timing.textContent = error.message;
    }
  });

  document.getElementById("decryptTextButton").addEventListener("click", async () => {
    const timing = document.getElementById("textCryptoTiming");
    try {
      if (!localTextCipher) throw new Error("Encrypt text first in this page session.");
      const decrypted = await decryptWithPassphrase(localTextCipher, requirePassphrase(), encoder.encode("local-text-demo"));
      document.getElementById("textDecrypted").value = decoder.decode(decrypted.plaintext);
      timing.textContent = `PBKDF2-SHA-256 key derivation: ${decrypted.keyDerivationMs.toFixed(3)} ms · AES-256-GCM authenticated decryption: ${decrypted.elapsedMs.toFixed(3)} ms. A wrong passphrase or modified ciphertext fails authentication.`;
    } catch (error) {
      timing.textContent = `Decryption failed: ${error.message}`;
    }
  });

  document.getElementById("localImageInput").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    const timing = document.getElementById("imageCryptoTiming");
    try {
      if (file.size > 4 * 1024 * 1024) throw new Error("Choose an image smaller than 4 MiB.");
      localImageName = file.name;
      localImageType = file.type || "application/octet-stream";
      const encrypted = await encryptWithPassphrase(
        new Uint8Array(await file.arrayBuffer()),
        requirePassphrase(),
        encoder.encode("local-image-demo")
      );
      localImageCipher = { salt: encrypted.salt, iv: encrypted.iv, ciphertext: encrypted.ciphertext };
      setNoise(document.getElementById("localNoise"), encrypted.ciphertext);
      const decrypted = await decryptWithPassphrase(localImageCipher, requirePassphrase(), encoder.encode("local-image-demo"));
      const image = document.getElementById("localDecryptedImage");
      image.src = URL.createObjectURL(new Blob([decrypted.plaintext], { type: localImageType }));
      image.alt = `Decrypted ${localImageName}`;
      timing.textContent = `${localImageName}: PBKDF2 key derivation ${encrypted.keyDerivationMs.toFixed(3)} ms; AES-GCM encryption ${encrypted.elapsedMs.toFixed(3)} ms; PBKDF2 decryption-key derivation ${decrypted.keyDerivationMs.toFixed(3)} ms; authenticated decryption ${decrypted.elapsedMs.toFixed(3)} ms. Noise visualizes ciphertext bytes.`;
    } catch (error) {
      timing.textContent = error.message;
    } finally {
      event.target.value = "";
    }
  });

  document.getElementById("metricsButton").addEventListener("click", async () => {
    const resultNode = document.getElementById("metricResults");
    resultNode.textContent = "Measuring…";
    try {
      const response = await fetch(`${BASE_PATH}/api/metrics`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sample: document.getElementById("metricSample").value }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Metrics request failed.");
      const fields = [
        ["Diffusion / avalanche", `${data.avalanche_bit_percent}%`, "Mean output bits changed after a one-bit plaintext change; 128 AES output bits per sample."],
        ["Key confusion", `${data.confusion_key_bit_percent}%`, "Output bits changed after flipping one key bit."],
        ["Character diffusion", `${data.diffusion_char_percent}%`, "Mean changed output bytes across one-bit plaintext changes."],
      ];
      resultNode.replaceChildren(...fields.map(([name, value, note]) => {
        const item = document.createElement("div");
        item.className = "metric";
        const strong = document.createElement("strong");
        strong.textContent = value;
        const label = document.createElement("span");
        label.textContent = `${name} · ${note}`;
        item.append(strong, label);
        return item;
      }));
      drawMetricsChart(data);
    } catch (error) {
      resultNode.textContent = error.message;
    }
  });

  document.getElementById("benchmarkButton").addEventListener("click", async (event) => {
    event.currentTarget.disabled = true;
    try {
      await runBrowserBenchmark();
    } catch (error) {
      document.getElementById("benchmarkResults").textContent = error.message;
    } finally {
      event.currentTarget.disabled = false;
    }
  });

  document.getElementById("hashButton").addEventListener("click", async () => {
    const input = encoder.encode(document.getElementById("hashInput").value);
    const started = performance.now();
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", input));
    document.getElementById("hashOutput").value = Array.from(digest, (byte) => byte.toString(16).padStart(2, "0")).join("");
    document.getElementById("hashTiming").textContent =
      `SHA-256 generation time: ${(performance.now() - started).toFixed(3)} ms for ${input.length} bytes. Change one move and generate again to compare digests.`;
  });

  document.getElementById("hmacSignButton").addEventListener("click", async () => {
    const status = document.getElementById("hmacStatus");
    try {
      const secret = document.getElementById("hmacSecret").value;
      if (!secret) throw new Error("Enter a shared secret first.");
      const message = document.getElementById("hmacMessage").value;
      const keyStarted = performance.now();
      const key = await crypto.subtle.importKey(
        "raw",
        encoder.encode(secret),
        { name: "HMAC", hash: "SHA-256" },
        false,
        ["sign", "verify"]
      );
      const keyImportMs = performance.now() - keyStarted;
      const signStarted = performance.now();
      const signature = new Uint8Array(await crypto.subtle.sign("HMAC", key, encoder.encode(message)));
      const signMs = performance.now() - signStarted;
      latestHmac = { key, signature, message };
      document.getElementById("hmacOutput").value = bytesToBase64(signature);
      document.getElementById("hmacTiming").textContent = `Key import: ${keyImportMs.toFixed(3)} ms · HMAC-SHA-256 generation: ${signMs.toFixed(3)} ms. HMAC has no decrypt operation.`;
      setResult(status, "HMAC generated for the current message. The secret remains in this page session.", "success");
    } catch (error) {
      setResult(status, error.message, "error");
    }
  });

  async function verifyLatestHmac() {
    const status = document.getElementById("hmacStatus");
    try {
      if (!latestHmac) throw new Error("Compute an HMAC first.");
      const message = document.getElementById("hmacMessage").value;
      const started = performance.now();
      const valid = await crypto.subtle.verify("HMAC", latestHmac.key, latestHmac.signature, encoder.encode(message));
      const verifyMs = performance.now() - started;
      document.getElementById("hmacTiming").textContent = `HMAC-SHA-256 verification: ${verifyMs.toFixed(3)} ms.`;
      setResult(status, valid ? "VALID: the message matches its HMAC." : "INVALID: message or HMAC was changed.", valid ? "success" : "error");
    } catch (error) {
      setResult(status, error.message, "error");
    }
  }

  document.getElementById("hmacVerifyButton").addEventListener("click", verifyLatestHmac);
  document.getElementById("hmacTamperButton").addEventListener("click", async () => {
    const field = document.getElementById("hmacMessage");
    field.value += " [modified]";
    await verifyLatestHmac();
  });

  document.getElementById("signButton").addEventListener("click", async () => {
    const message = document.getElementById("signatureInput").value;
    const started = performance.now();
    const signature = new Uint8Array(await crypto.subtle.sign(
      { name: "ECDSA", hash: "SHA-256" },
      signatureKeyPair.privateKey,
      encoder.encode(message)
    ));
    const signMs = performance.now() - started;
    const publicJwk = await crypto.subtle.exportKey("jwk", signatureKeyPair.publicKey);
    latestSignature = signature;
    document.getElementById("signatureOutput").value = bytesToBase64(signature);
    document.getElementById("publicKeyOutput").value = bytesToBase64(encoder.encode(canonicalize(publicJwk)));
    localStorage.setItem("caissaCryptoLabSignature", JSON.stringify({
      message,
      signature: bytesToBase64(signature),
      publicKey: publicJwk,
      algorithm: "ECDSA P-256 / SHA-256",
      storedAt: new Date().toISOString(),
    }));
    document.getElementById("signatureTiming").textContent =
      `Signature generation: ${signMs.toFixed(3)} ms. Signature and public key stored in this browser's localStorage; private key remains in page memory.`;
    setResult(document.getElementById("signatureStatus"), "Signed game record saved locally. A digital signature provides integrity and key-possession evidence, not confidentiality.", "success");
  });

  document.getElementById("verifyButton").addEventListener("click", async () => {
    try {
      const stored = JSON.parse(localStorage.getItem("caissaCryptoLabSignature") || "null");
      if (!stored) throw new Error("Sign a game record first.");
      const publicKey = await crypto.subtle.importKey(
        "jwk",
        stored.publicKey,
        { name: "ECDSA", namedCurve: "P-256" },
        false,
        ["verify"]
      );
      const started = performance.now();
      const valid = await crypto.subtle.verify(
        { name: "ECDSA", hash: "SHA-256" },
        publicKey,
        base64ToBytes(stored.signature),
        encoder.encode(stored.message)
      );
      document.getElementById("signatureTiming").textContent =
        `Signature verification: ${(performance.now() - started).toFixed(3)} ms.`;
      setResult(document.getElementById("signatureStatus"), valid ? "VALID: stored signature matches the stored game record." : "INVALID: signature does not match the record.", valid ? "success" : "error");
    } catch (error) {
      setResult(document.getElementById("signatureStatus"), error.message, "error");
    }
  });

  document.getElementById("tamperButton").addEventListener("click", async () => {
    try {
      const stored = JSON.parse(localStorage.getItem("caissaCryptoLabSignature") || "null");
      if (!stored) throw new Error("Sign a game record first.");
      const publicKey = await crypto.subtle.importKey(
        "jwk",
        stored.publicKey,
        { name: "ECDSA", namedCurve: "P-256" },
        false,
        ["verify"]
      );
      const modified = `${stored.message}\n1... altered move`;
      const started = performance.now();
      const valid = await crypto.subtle.verify(
        { name: "ECDSA", hash: "SHA-256" },
        publicKey,
        base64ToBytes(stored.signature),
        encoder.encode(modified)
      );
      document.getElementById("signatureTiming").textContent =
        `Tampered-record verification: ${(performance.now() - started).toFixed(3)} ms.`;
      setResult(document.getElementById("signatureStatus"), valid ? "UNEXPECTED: modified record verified." : "EXPECTED: verification failed after changing the game record.", valid ? "error" : "success");
    } catch (error) {
      setResult(document.getElementById("signatureStatus"), error.message, "error");
    }
  });

  try {
    await refreshInbox();
  } catch (error) {
    inbox.textContent = error.message;
  }
  window.setInterval(() => {
    refreshInbox().catch(() => {});
  }, 4000);
}

document.addEventListener("DOMContentLoaded", () => {
  initialize().catch((error) => {
    document.getElementById("healthStatus").textContent = `Initialization failed: ${error.message}`;
    document.querySelector(".status-dot").classList.add("offline");
  });
});
