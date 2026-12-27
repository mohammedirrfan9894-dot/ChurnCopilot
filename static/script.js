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

        document.getElementById("statTotal").textContent = total;
        document.getElementById("statHighRisk").textContent = highRisk;
        document.getElementById("statRevenue").textContent = "$" + revenueAtRisk.toFixed(2);

        const tbody = document.getElementById("customerTableBody");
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

document.getElementById("uploadBtn").addEventListener("click", async () => {
    const fileInput = document.getElementById("csvFile");
    const statusEl = document.getElementById("uploadStatus");

    if (!fileInput.files.length) {
        statusEl.style.display = "block";
        statusEl.className = "status-msg alert alert-error";
        statusEl.textContent = "Please choose a .csv file first.";
        return;
    }

    const formData = new FormData();
    formData.append("file", fileInput.files[0]);

    statusEl.style.display = "block";
    statusEl.className = "status-msg alert alert-success";
    statusEl.textContent = "Uploading and running churn predictions...";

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
            statusEl.textContent = result.message || "Uploaded and analyzed successfully!";
            setTimeout(loadCustomers, 600);
        } else {
            statusEl.className = "status-msg alert alert-error";
            statusEl.textContent = "Upload failed: " + (result.error || res.status);
        }
    } catch (err) {
        statusEl.className = "status-msg alert alert-error";
        statusEl.textContent = "Network error: " + err.message;
    }
});

async function draftEmail(customer) {
    const modal = document.getElementById("emailModal");
    const textarea = document.getElementById("emailDraftText");
    document.getElementById("modalTitle").textContent = `AI Retention Email — ${customer.name}`;
    textarea.value = "Generating personalized email draft with Gemini...";
    modal.style.display = "flex";

    try {
        const res = await fetch("/api/generate-email", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                customer_id: customer.id
            })
        });
        const data = await res.json();
        if (data.body) {
            textarea.value = `Subject: ${data.subject}\n\n${data.body}`;
        } else {
            textarea.value = data.error || "Could not generate email draft.";
        }
    } catch (err) {
        textarea.value = "Error generating email: " + err.message;
    }
}

document.getElementById("closeModal").addEventListener("click", () => {
    document.getElementById("emailModal").style.display = "none";
});

document.getElementById("copyEmailBtn").addEventListener("click", () => {
    const textarea = document.getElementById("emailDraftText");
    navigator.clipboard.writeText(textarea.value);
    const btn = document.getElementById("copyEmailBtn");
    btn.textContent = "Copied!";
    setTimeout(() => btn.textContent = "Copy Email", 1500);
});

const refreshBtn = document.getElementById("refreshBtn");
if (refreshBtn) {
    refreshBtn.addEventListener("click", loadCustomers);
}

loadCustomers();