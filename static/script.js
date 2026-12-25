document.addEventListener("DOMContentLoaded", () => {
  loadCustomers();

  const uploadForm = document.getElementById("upload-form");
  if (uploadForm) {
    uploadForm.addEventListener("submit", handleUpload);
  }
});

// 1. Handle CSV Upload
async function handleUpload(e) {
  e.preventDefault();

  const fileInput = document.getElementById("csv-file");
  const statusEl = document.getElementById("upload-status");
  const uploadBtn = document.getElementById("upload-btn");

  if (!fileInput || !fileInput.files || fileInput.files.length === 0) {
    statusEl.textContent = "Please select a CSV file first.";
    statusEl.style.color = "#dc2626";
    return;
  }

  const formData = new FormData();
  formData.append("file", fileInput.files[0]);

  statusEl.textContent = "Uploading and analyzing customer data...";
  statusEl.style.color = "#2563eb";
  uploadBtn.disabled = true;

  try {
    // Do NOT set Content-Type header manually with FormData
    const res = await fetch("/upload", {
      method: "POST",
      body: formData,
    });

    const data = await res.json();

    if (!res.ok) {
      statusEl.textContent = data.error || "Upload failed. Please try again.";
      statusEl.style.color = "#dc2626";
      return;
    }

    statusEl.textContent = data.message || "CSV uploaded successfully!";
    statusEl.style.color = "#16a34a";
    fileInput.value = "";
    loadCustomers();
  } catch (err) {
    console.error("Upload error:", err);
    statusEl.textContent = "Network error while uploading CSV.";
    statusEl.style.color = "#dc2626";
  } finally {
    uploadBtn.disabled = false;
  }
}

// 2. Load Customers & KPI Stats
async function loadCustomers() {
  const tbody = document.getElementById("customers-tbody");
  if (!tbody) return;

  try {
    const res = await fetch("/api/customers");
    if (!res.ok) throw new Error("Failed to load customers");

    const customers = await res.json();
    updateStats(customers);

    if (!Array.isArray(customers) || customers.length === 0) {
      tbody.innerHTML = `<tr><td colspan="6" class="muted center">No customers yet. Upload a CSV to get started.</td></tr>`;
      return;
    }

    tbody.innerHTML = customers
      .map((c) => {
        const riskPct =
          c.churn_probability !== undefined
            ? `${Math.round(c.churn_probability * 100)}%`
            : c.risk_score || "N/A";
        const spend =
          c.monthly_spend !== undefined ? `$${Number(c.monthly_spend).toFixed(2)}` : "$0";
        const isHigh = (c.churn_probability || 0) >= 0.6 || c.risk_level === "High";

        return `
          <tr>
            <td>${escapeHtml(c.name || c.customer_id || "Customer")}</td>
            <td>${escapeHtml(c.plan || c.subscription_type || "Standard")}</td>
            <td>${spend}</td>
            <td style="font-weight: 600; color: ${isHigh ? "#dc2626" : "#16a34a"};">
              ${riskPct}
            </td>
            <td>${escapeHtml(c.top_signal || c.reason || "Usage drop")}</td>
            <td>
              <button
                type="button"
                class="btn btn-primary"
                onclick="generateEmail('${escapeHtml(String(c.id || c.customer_id || ""))}', '${escapeHtml(c.name || c.customer_id || "Customer")}')"
              >
                Draft Email
              </button>
            </td>
          </tr>
        `;
      })
      .join("");
  } catch (err) {
    console.error("Load customers error:", err);
    tbody.innerHTML = `<tr><td colspan="6" class="muted center">Could not load customers.</td></tr>`;
  }
}

function updateStats(customers) {
  const totalEl = document.getElementById("stat-total");
  const highRiskEl = document.getElementById("stat-high-risk");
  const revenueEl = document.getElementById("stat-revenue");

  if (!Array.isArray(customers)) return;

  const total = customers.length;
  const highRiskList = customers.filter(
    (c) => (c.churn_probability || 0) >= 0.6 || c.risk_level === "High"
  );
  const revAtRisk = highRiskList.reduce(
    (sum, c) => sum + (Number(c.monthly_spend) || 0),
    0
  );

  if (totalEl) totalEl.textContent = total;
  if (highRiskEl) highRiskEl.textContent = highRiskList.length;
  if (revenueEl) revenueEl.textContent = `$${revAtRisk.toFixed(2)}`;
}

// 3. AI Retention Email Modal
async function generateEmail(customerId, customerName) {
  const modal = document.getElementById("email-modal");
  const infoEl = document.getElementById("modal-customer-info");
  const subjectEl = document.getElementById("email-subject");
  const bodyEl = document.getElementById("email-body");

  modal.style.display = "flex";
  infoEl.textContent = `Generating AI retention draft for ${customerName}...`;
  subjectEl.value = "Loading...";
  bodyEl.value = "Please wait while Gemini drafts the retention email...";

  try {
    const res = await fetch("/api/generate-email", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ customer_id: customerId }),
    });

    const data = await res.json();
    if (!res.ok) {
      subjectEl.value = "Error";
      bodyEl.value = data.error || "Failed to generate email draft.";
      return;
    }

    infoEl.textContent = `Customer: ${customerName}`;
    subjectEl.value = data.subject || `We'd love to keep you on board, ${customerName}`;
    bodyEl.value = data.body || data.email || "";
  } catch (err) {
    console.error("Email error:", err);
    subjectEl.value = "Error";
    bodyEl.value = "Network error while generating email.";
  }
}

function closeModal() {
  const modal = document.getElementById("email-modal");
  if (modal) modal.style.display = "none";
}

function copyEmail() {
  const subject = document.getElementById("email-subject").value;
  const body = document.getElementById("email-body").value;
  navigator.clipboard.writeText(`Subject: ${subject}\n\n${body}`);
  alert("Email copied to clipboard!");
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}
