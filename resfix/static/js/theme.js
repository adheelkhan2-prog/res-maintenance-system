// Runs in <head> before the page paints, so dark mode doesn't flash white.
(function () {
  var saved = null;
  try { saved = localStorage.getItem("resfix-theme"); } catch (e) { /* private mode */ }
  var theme = saved || (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  document.documentElement.setAttribute("data-bs-theme", theme);
})();
