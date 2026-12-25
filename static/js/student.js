const form = document.getElementById("lookup-form");
const input = document.getElementById("cert-id-input");
const statusEl = document.getElementById("status-message");
const resultCard = document.getElementById("result-card");
const previewContainer = document.getElementById("preview-container");
const openBtn = document.getElementById("open-btn");
const downloadBtn = document.getElementById("download-btn");

function showStatus(message, type = "info") {
  statusEl.textContent = message;
  statusEl.className = `status ${type}`;
}

function clearStatus() {
  statusEl.className = "status hidden";
  statusEl.textContent = "";
}

function renderCertificate(cert) {
  document.getElementById("res-cert-id").textContent = cert.cert_id;
  document.getElementById("res-student-name").textContent = cert.student_name;
  document.getElementById("res-course-name").textContent = cert.course_name;
  document.getElementById("res-issue-date").textContent = cert.issue_date;

  previewContainer.innerHTML = "";

  if (!cert.has_file) {
    openBtn.classList.add("hidden");
    downloadBtn.classList.add("hidden");
    showStatus("Certificate ID is valid, but the certificate file has not been uploaded yet.", "info");
    resultCard.classList.remove("hidden");
    return;
  }

  openBtn.classList.remove("hidden");
  downloadBtn.classList.remove("hidden");
  openBtn.href = cert.preview_url;
  downloadBtn.href = cert.download_url;

  if (cert.file_ext === ".pdf") {
    const iframe = document.createElement("iframe");
    iframe.src = cert.preview_url;
    iframe.title = `Certificate ${cert.cert_id}`;
    previewContainer.appendChild(iframe);
  } else {
    const img = document.createElement("img");
    img.src = cert.preview_url;
    img.alt = `Certificate for ${cert.student_name}`;
    previewContainer.appendChild(img);
  }

  resultCard.classList.remove("hidden");
}

async function lookupById(certId) {
  clearStatus();
  resultCard.classList.add("hidden");

  try {
    const res = await fetch(`/api/certificate/${encodeURIComponent(certId)}`);
    const data = await res.json();
    if (!res.ok) {
      showStatus(data.error || "Certificate not found.", "error");
      return;
    }
    renderCertificate(data.certificate);
  } catch {
    showStatus("Unable to reach server. Please try again.", "error");
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const certId = input.value.trim();
  if (!certId) {
    showStatus("Please enter a Certificate ID.", "error");
    return;
  }
  lookupById(certId);
});

const params = new URLSearchParams(window.location.search);
const presetId = params.get("id");
if (presetId) {
  input.value = presetId;
  lookupById(presetId);
}
