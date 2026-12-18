document.addEventListener("DOMContentLoaded", () => {
    const mobileBtn = document.getElementById("mobileMenuBtn");
    const collapseBtn = document.getElementById("collapseSidebarBtn");
    const sidebar = document.getElementById("sidebarMenu");

    if (mobileBtn && sidebar) {
        mobileBtn.addEventListener("click", () => sidebar.classList.toggle("open"));
    }
    if (collapseBtn && sidebar) {
        collapseBtn.addEventListener("click", () => sidebar.classList.toggle("collapsed"));
    }

    // Show / Hide password toggles
    document.querySelectorAll("[data-toggle-password]").forEach(btn => {
        btn.addEventListener("click", () => {
            const targetId = btn.getAttribute("data-toggle-password");
            const input = document.getElementById(targetId);
            if (!input) return;
            const isPwd = input.type === "password";
            input.type = isPwd ? "text" : "password";
            btn.innerHTML = isPwd
                ? '<i class="bi bi-eye-slash"></i>'
                : '<i class="bi bi-eye"></i>';
        });
    });
});
