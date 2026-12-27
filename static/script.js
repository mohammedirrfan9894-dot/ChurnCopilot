async function loadCustomers() {
    try {
        const res = await fetch("/api/customers");
        if (!res.ok) {
            console.error("Failed to load customers: HTTP", res.status);
            return;
        }
        const customers = await res.json();

        const total = customers.length;
        const highRisk = customers.filter(c => c.risk_level === "High").length;
        const revenueAtRisk = customers
            .filter(c => c.risk_level === "High")
            .reduce((sum, c) => sum + (parseFloat(c.monthly_spend) || 0), 0);

        const statTotal = document.getElementById("statTotal");
        const statHighRisk = document.getElementById("statHighRisk");
        const statRevenue = document.getElementById("statRevenue");

        if (statTotal) statTotal.textContent = total;
        if (statHighRisk) statHighRisk.textContent = highRisk;
        if (statRevenue) statRevenue.textContent = "$" + revenueAtRisk.toFixed(2);

        const tbody = document.getElementById("customerTableBody") || document.querySelector("tbody");
        if (!tbody) return;

        if (!customers || customers.length === 0) {
            tbody.innerHTML = '<tr><td colspan="6" class="empty-cell">No customers uploaded yet. Upload your sample CSV above.</td></tr>';
            return;
        }

        tbody.innerHTML = customers.map(c => {
            const badgeClass = c.risk_level === "High" ? "badge-high" : (c.risk_level === "Medium" ? "badge-med" : "badge-low");
            const pct = Math.round((c.churn_probability || 0) * 100);
            const plan = c.plan || c.plan_type || "-";
            const reason = c.top_signal || c.top_reason || "-";
            return `
                <tr>
                    <td><strong>${c.name}</strong></td>
                    <td>${plan}</td>
                    <td>$${(parseFloat(c.monthly_spend) || 0).toFixed(2)}</td>
                    <td><span class="badge ${badgeClass}">${c.risk_level} (${pct}%)</span></td>
                    <td>${reason}</td>
                    <td>
                        <button class="btn-outline btn-sm" onclick='draftEmail(${JSON.stringify(c)})'>Draft Email</button>
                    </td>
                </tr>
            `;
        }).join("");
    } catch (err) {
        console.error("Failed to load customers:", err);
    }
}

async function handleUpload(e) {
    if (e) e.preventDefault();

    const fileInput = document.getElementById("csvFile") || document.querySelector('input[type="file"]');
    let statusEl = document.getElementById("uploadStatus");

    if (!fileInput || !fileInput.files.length) {
        if (statusEl) {
            statusEl.style.display = "block";
            statusEl.className = "status-msg alert alert-error";
            statusEl.textContent = "Please choose a .csv file first.";
        } else {
            alert("Please choose a .csv file first.");
        }
        return;
    }

    const formData = new FormData();
    formData.append("file", fileInput.files[0]);

    if (statusEl) {
        statusEl.style.display = "block";
        statusEl.className = "status-msg alert alert-success";
        statusEl.textContent = "Uploading and running churn predictions...";
    }

    try {
        const res = await fetch("/upload", { method: "POST", body: formData });
        const text = await res.text();
        let result = {};
        try {
            result = JSON.parse(text);
        } catch {
            result = { error: "Server returned HTTP " + res.status };
        }

        if (res.ok) {
            if (statusEl) statusEl.textContent = result.message || "Uploaded and analyzed successfully!";
            setTimeout(loadCustomers, 600);
        } else {
            if (statusEl) {
                statusEl.className = "status-msg alert alert-error";
                statusEl.textContent = "Upload failed: " + (result.error || res.status);
            } else {
                alert("Upload failed: " + (result.error || res.status));
            }
        }
    } catch (err) {
        if (statusEl) {
            statusEl.className = "status-msg alert alert-error";
            statusEl.textContent = "Network error: " + err.message;
        }
    }
}

async function draftEmail(customer) {
    const modal = document.getElementById("emailModal");
    const textarea = document.getElementById("emailDraftText");
    const modalTitle = document.getElementById("modalTitle");

    if (modalTitle) modalTitle.textContent = `AI Retention Email — ${customer.name}`;
    if (textarea) textarea.value = "Generating personalized email draft with Gemini...";
    if (modal) modal.style.display = "flex";

    try {
        const res = await fetch("/api/generate-email", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ customer_id: customer.id })
        });
        const data = await res.json();
        const emailText = data.body ? `Subject: ${data.subject}\n\n${data.body}` : (data.error || "Could not generate email draft.");
        if (textarea) {
            textarea.value = emailText;
        } else {
            alert(emailText);
        }
    } catch (err) {
        if (textarea) textarea.value = "Error generating email: " + err.message;
    }
}

document.addEventListener("DOMContentLoaded", () => {
    const uploadBtn = document.getElementById("uploadBtn");
    const uploadForm = document.querySelector("form");
    if (uploadBtn) {
        uploadBtn.addEventListener("click", handleUpload);
    } else if (uploadForm) {
        uploadForm.addEventListener("submit", handleUpload);
    }

    const closeModal = document.getElementById("closeModal");
    if (closeModal) {
        closeModal.addEventListener("click", () => {
            const modal = document.getElementById("emailModal");
            if (modal) modal.style.display = "none";
        });
    }

    const copyEmailBtn = document.getElementById("copyEmailBtn");
    if (copyEmailBtn) {
        copyEmailBtn.addEventListener("click", () => {
            const textarea = document.getElementById("emailDraftText");
            if (textarea) {
                navigator.clipboard.writeText(textarea.value);
                copyEmailBtn.textContent = "Copied!";
                setTimeout(() => copyEmailBtn.textContent = "Copy Email", 1500);
            }
        });
    }

    const refreshBtn = document.getElementById("refreshBtn");
    if (refreshBtn) {
        refreshBtn.addEventListener("click", loadCustomers);
    }

    loadCustomers();
});