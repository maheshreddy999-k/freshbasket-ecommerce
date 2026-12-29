function showToast(message, isError = false) {
  let toast = document.getElementById("toast");
  if (!toast) {
    toast = document.createElement("div");
    toast.id = "toast";
    toast.className = "toast";
    document.body.appendChild(toast);
  }
  toast.textContent = message;
  toast.className = "toast show" + (isError ? " error" : "");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => {
    toast.classList.remove("show");
  }, 2600);
}

// AJAX Add-to-Cart forms
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("form.ajax-cart-form").forEach((form) => {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = form.querySelector("button[type='submit']");
      const origText = btn ? btn.textContent : "";
      if (btn) btn.disabled = true;

      try {
        const res = await fetch(form.action, {
          method: "POST",
          body: new FormData(form),
          headers: { "X-Requested-With": "XMLHttpRequest" },
        });
        const data = await res.json();
        if (data.ok) {
          const badge = document.getElementById("nav-cart-count");
          if (badge) badge.textContent = data.cart_count;
          showToast(data.message);
          if (btn) {
            btn.textContent = "Added ✓";
            setTimeout(() => { btn.textContent = origText; }, 1100);
          }
        } else {
          showToast(data.message || "Could not add item", true);
        }
      } catch (err) {
        form.submit();
      } finally {
        if (btn) btn.disabled = false;
      }
    });
  });

  // Payment method selector on checkout page
  const payRadios = document.querySelectorAll("input[name='payment_method']");
  if (payRadios.length) {
    const syncPayment = () => {
      document.querySelectorAll(".pay-option").forEach((el) => el.classList.remove("active"));
      document.querySelectorAll(".pay-panel").forEach((el) => el.classList.remove("active"));
      const checked = document.querySelector("input[name='payment_method']:checked");
      if (checked) {
        checked.closest(".pay-option")?.classList.add("active");
        const panel = document.getElementById("panel-" + checked.dataset.panel);
        if (panel) panel.classList.add("active");
      }
    };
    payRadios.forEach((r) => r.addEventListener("change", syncPayment));
    syncPayment();
  }
});
