async function loadCustomers() {
    try {
        const res = await fetch("/api/customers");
        if (!res.ok) {
            console.error("Failed to load customers: HTTP", res.status);
            return;
        }
        const data = await res.json();

        document.getElementById("statTotal").textContent = data.stats.total;
        document.getElementById("statHighRisk").textContent = data.stats.high_risk;
        document.getElementById("statRevenue").textContent = "$" + data.stats.revenue_at_risk;

        const tbody = document.getElementById("customerTableBody");
        if (!data.customers || data.customers.length === 0) {
            tbody.innerHTML = '<tr><td colspan="6" class="empty-cell">No customers uploaded yet. Upload your sample CSV above.</td></tr>';
            return;
        }

        tbody.innerHTML = data.customers.map(c => {
            const badgeClass = c.risk_level === "High" ? "badge-high" : (c.risk_level === "Medium" ? "badge-med" : "badge-low");
            return `
                <tr>
                    <td><strong>${c.name}</strong><br><small>${c.email || ""}</small></td>
                    <td>${c.plan_type || "-"}</td>
                    <td>$${c.monthly_spend || 0}</td>
                    <td><span class="badge ${badgeClass}">${c.risk_level} (${c.churn_probability}%)</span></td>
                    <td>${c.top_reason || "-"}</td>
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
        const res = await fetch("/api/upload", { method: "POST", body: formData });
        const text = await res.text();
        let result = {};
        try {
            result = JSON.parse(text);
        } catch {
            result = { error: "Server returned HTTP " + res.status };
        }

        if (res.ok) {
            statusEl.textContent = `Processing ${result.rows} rows... refreshing table.`;
            setTimeout(loadCustomers, 1200);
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
                customer_id: customer.id,
                name: customer.name,
                plan_type: customer.plan_type,
                monthly_spend: customer.monthly_spend,
                risk_level: customer.risk_level,
                top_reason: customer.top_reason
            })
        });
        const data = await res.json();
        textarea.value = data.email_draft || "Could not generate email draft.";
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

document.getElementById("refreshBtn").addEventListener("click", loadCustomers);

// Initial load
loadCustomers();