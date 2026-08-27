/**
 * Gestor de Tema Claro / Oscuro con persistencia en localStorage.
 */
(function() {
    const htmlEl = document.documentElement;
    const themeBtn = document.getElementById("theme-btn");
    const themeText = document.getElementById("theme-text");

    function applyTheme(theme) {
        htmlEl.setAttribute("data-theme", theme);
        try {
            localStorage.setItem("dlt_theme", theme);
        } catch (e) {}
        if (themeText) {
            themeText.textContent = theme === "dark" ? "Claro" : "Oscuro";
        }
    }

    const savedTheme = (function() {
        try {
            return localStorage.getItem("dlt_theme") || "dark";
        } catch (e) {
            return "dark";
        }
    })();

    applyTheme(savedTheme);

    if (themeBtn) {
        themeBtn.addEventListener("click", () => {
            const current = htmlEl.getAttribute("data-theme") || "dark";
            const next = current === "dark" ? "light" : "dark";
            applyTheme(next);
        });
    }

    window.DLT_Theme = { applyTheme };
})();
