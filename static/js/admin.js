const loginCard = document.getElementById("login-card");
const dashboard = document.getElementById("admin-dashboard");
const logoutBtn = document.getElementById("logout-btn");
const loginForm = document.getElementById("login-form");
const loginError = document.getElementById("login-error");
const createForm = document.getElementById("create-form");
const createStatus = document.getElementById("create-status");
const attachFileForm = document.getElementById("attach-file-form");
const attachFileInput = document.getElementById("attach-certificate-file");
const attachStatus = document.getElementById("attach-status");
const uploadTargetIdEl = document.getElementById("upload-target-id");
const tableStatus = document.getElementById("table-status");
const idBanner = document.getElementById("generated-id-banner");
const generatedIdEl = document.getElementById("generated-cert-id");
const generatedUrlEl = document.getElementById("generated-verify-url");
const generatedQrImg = document.getElementById("generated-qr-img");
const downloadQrBtn = document.getElementById("download-qr-btn");
const copyIdBtn = document.getElementById("copy-id-btn");
const copyLinkBtn = document.getElementById("copy-link-btn");
const publicBaseUrlInput = document.getElementById("public-base-url");
const replaceFileInput = document.getElementById("replace-file-input");
const tableBody = document.getElementById("cert-table-body");
const tableFilter = document.getElementById("table-filter");

let cachedCertificates = [];
let activeCertId = null;
let pendingReplaceCertId = null;

const savedBaseUrl = localStorage.getItem("cert_portal_public_base_url") || "";
if (savedBaseUrl) {
  publicBaseUrlInput.value = savedBaseUrl;
}

function getBaseUrl() {
  const custom = publicBaseUrlInput.value.trim().replace(/\/+$/, "");
  if (/^https?:\/\/[^/]+/i.test(custom)) {
    return custom;
  }
  return window.location.origin;
}

function getVerifyUrl(certId) {
  return `${getBaseUrl()}/?id=${encodeURIComponent(certId)}`;
}

function getQrUrl(certId, download = false) {
  const params = new URLSearchParams({ base_url: getBaseUrl() });
  if (download) {
    params.set("download", "1");
  }
  return `/api/admin/certificates/${encodeURIComponent(certId)}/qr?${params.toString()}`;
}

function setStatus(el, message, type = "info") {
  el.textContent = message;
  el.className = `status ${type}`;
}

function showCertificateBanner(cert) {
  activeCertId = cert.cert_id;
  const verifyUrl = getVerifyUrl(cert.cert_id);
  generatedIdEl.textContent = cert.cert_id;
  uploadTargetIdEl.textContent = cert.cert_id;
  generatedUrlEl.textContent = verifyUrl;
  generatedQrImg.src = `${getQrUrl(cert.cert_id)}&_=${Date.now()}`;
  downloadQrBtn.href = getQrUrl(cert.cert_id, true);
  downloadQrBtn.download = `${cert.cert_id}-qr.png`;
  attachStatus.className = "status hidden";
  idBanner.classList.remove("hidden");
}

publicBaseUrlInput.addEventListener("input", () => {
  localStorage.setItem("cert_portal_public_base_url", publicBaseUrlInput.value.trim());
  if (activeCertId && !idBanner.classList.contains("hidden")) {
    showCertificateBanner({ cert_id: activeCertId });
  }
});

async function checkSession() {
  const res = await fetch("/api/admin/session");
  const data = await res.json();
  if (data.authenticated) {
    loginCard.classList.add("hidden");
    dashboard.classList.remove("hidden");
    logoutBtn.classList.remove("hidden");
    await loadCertificates();
  } else {
    dashboard.classList.add("hidden");
    logoutBtn.classList.add("hidden");
    loginCard.classList.remove("hidden");
  }
}

async function loadCertificates() {
  const res = await fetch("/api/admin/certificates");
  if (!res.ok) return;
  const data = await res.json();
  cachedCertificates = data.certificates || [];
  renderTable();
}

function renderTable() {
  const query = tableFilter.value.trim().toLowerCase();
  const filtered = cachedCertificates.filter(
    (item) =>
      item.cert_id.toLowerCase().includes(query) ||
      item.student_name.toLowerCase().includes(query) ||
      item.course_name.toLowerCase().includes(query)
  );

  tableBody.innerHTML = "";
  if (filtered.length === 0) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 6;
    cell.textContent = "No certificates found.";
    row.appendChild(cell);
    tableBody.appendChild(row);
    return;
  }

  for (const cert of filtered) {
    const row = document.createElement("tr");

    const idCell = document.createElement("td");
    idCell.innerHTML = `<code>${cert.cert_id}</code>`;

    const nameCell = document.createElement("td");
    nameCell.textContent = cert.student_name;

    const courseCell = document.createElement("td");
    courseCell.textContent = cert.course_name;

    const dateCell = document.createElement("td");
    dateCell.textContent = cert.issue_date;

    const statusCell = document.createElement("td");
    const statusPill = document.createElement("span");
    statusPill.className = cert.has_file ? "pill pill-ok" : "pill pill-pending";
    statusPill.textContent = cert.has_file ? "Uploaded" : "Pending File";
    statusCell.appendChild(statusPill);

    const actionsCell = document.createElement("td");
    actionsCell.className = "actions-cell";

    const qrBtn = document.createElement("button");
    qrBtn.type = "button";
    qrBtn.className = "btn btn-sm btn-success";
    qrBtn.textContent = "Show QR";
    qrBtn.addEventListener("click", () => {
      showCertificateBanner(cert);
      idBanner.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });

    const uploadOrReplaceBtn = document.createElement("button");
    uploadOrReplaceBtn.type = "button";
    uploadOrReplaceBtn.className = "btn btn-sm btn-primary";
    uploadOrReplaceBtn.textContent = cert.has_file ? "Replace File" : "Upload File";
    uploadOrReplaceBtn.addEventListener("click", () => {
      pendingReplaceCertId = cert.cert_id;
      replaceFileInput.value = "";
      replaceFileInput.click();
    });

    const viewLink = document.createElement("a");
    viewLink.className = "btn btn-sm btn-secondary";
    viewLink.href = `/?id=${encodeURIComponent(cert.cert_id)}`;
    viewLink.target = "_blank";
    viewLink.textContent = "Student View";

    actionsCell.append(qrBtn, uploadOrReplaceBtn, viewLink);

    if (cert.has_file) {
      const dlLink = document.createElement("a");
      dlLink.className = "btn btn-sm btn-secondary";
      dlLink.href = cert.download_url;
      dlLink.textContent = "Download";
      actionsCell.appendChild(dlLink);
    }

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn btn-sm btn-danger";
    delBtn.textContent = "Delete";
    delBtn.addEventListener("click", () => deleteCertificate(cert.cert_id));

    actionsCell.appendChild(delBtn);
    row.append(idCell, nameCell, courseCell, dateCell, statusCell, actionsCell);
    tableBody.appendChild(row);
  }
}

async function uploadFileForCert(certId, file, statusEl) {
  const formData = new FormData();
  formData.append("certificate_file", file);

  const res = await fetch(`/api/admin/certificates/${encodeURIComponent(certId)}/file`, {
    method: "POST",
    body: formData,
  });
  const data = await res.json();

  if (!res.ok) {
    setStatus(statusEl, data.error || "Failed to upload certificate file.", "error");
    return false;
  }

  setStatus(statusEl, `Certificate file saved for ${certId}.`, "info");
  await loadCertificates();
  return true;
}

attachFileForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!activeCertId) {
    setStatus(attachStatus, "Generate a Certificate ID first.", "error");
    return;
  }
  const file = attachFileInput.files[0];
  if (!file) {
    setStatus(attachStatus, "Please choose a certificate file.", "error");
    return;
  }
  const ok = await uploadFileForCert(activeCertId, file, attachStatus);
  if (ok) {
    attachFileForm.reset();
  }
});

replaceFileInput.addEventListener("change", async () => {
  const file = replaceFileInput.files[0];
  if (!file || !pendingReplaceCertId) return;

  const certId = pendingReplaceCertId;
  pendingReplaceCertId = null;
  await uploadFileForCert(certId, file, tableStatus);
});

async function deleteCertificate(certId) {
  const res = await fetch(`/api/admin/certificates/${encodeURIComponent(certId)}`, {
    method: "DELETE",
  });
  if (res.ok) {
    if (activeCertId === certId) {
      activeCertId = null;
      idBanner.classList.add("hidden");
    }
    await loadCertificates();
  }
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  loginError.classList.add("hidden");
  const password = document.getElementById("admin-password").value;

  const res = await fetch("/api/admin/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password }),
  });

  if (!res.ok) {
    const data = await res.json();
    setStatus(loginError, data.error || "Login failed.", "error");
    return;
  }

  loginForm.reset();
  await checkSession();
});

logoutBtn.addEventListener("click", async () => {
  await fetch("/api/admin/logout", { method: "POST" });
  await checkSession();
});

createForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  createStatus.className = "status hidden";

  const payload = {
    student_name: document.getElementById("student-name").value.trim(),
    course_name: document.getElementById("course-name").value.trim(),
    issue_date: document.getElementById("issue-date").value.trim(),
  };

  const res = await fetch("/api/admin/certificates", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();

  if (!res.ok) {
    setStatus(createStatus, data.error || "Failed to generate ID.", "error");
    return;
  }

  const cert = data.certificate;
  showCertificateBanner(cert);
  setStatus(
    createStatus,
    `Generated ID ${cert.cert_id} for ${cert.student_name}. Upload the certificate file below once your QR is added.`,
    "info"
  );
  createForm.reset();
  await loadCertificates();
});

copyIdBtn.addEventListener("click", async () => {
  const idText = generatedIdEl.textContent;
  if (!idText) return;
  await navigator.clipboard.writeText(idText);
  copyIdBtn.textContent = "Copied!";
  setTimeout(() => {
    copyIdBtn.textContent = "Copy ID";
  }, 1500);
});

copyLinkBtn.addEventListener("click", async () => {
  const urlText = generatedUrlEl.textContent;
  if (!urlText) return;
  await navigator.clipboard.writeText(urlText);
  copyLinkBtn.textContent = "Copied!";
  setTimeout(() => {
    copyLinkBtn.textContent = "Copy Verify Link";
  }, 1500);
});

tableFilter.addEventListener("input", renderTable);

checkSession();
