// Only used by the static online demo: forms are shown but not sent, because there is no server behind it.
(function () {
  "use strict";
  var timer;
  function toast(text) {
    var el = document.querySelector(".demo-toast");
    if (!el) {
      el = document.createElement("div");
      el.className = "demo-toast";
      el.setAttribute("role", "status");
      document.body.appendChild(el);
    }
    el.textContent = text;
    el.classList.add("show");
    clearTimeout(timer);
    timer = setTimeout(function () { el.classList.remove("show"); }, 3500);
  }
  var message = "This is the online demo, so nothing is saved. Run ResFix yourself to try this.";

  document.addEventListener("submit", function (e) {
    var form = e.target;
    var action = form.getAttribute("action") || "";
    e.preventDefault();
    if (/index\.html/.test(action)) { window.location.href = action; return; } // "Sign out" goes back to the start
    if (form.method && form.method.toLowerCase() === "get" && !form.getAttribute("action")) {
      toast("Filtering and searching need the full app. Showing the default list.");
      return;
    }
    toast(message);
  }, true);

  document.addEventListener("click", function (e) {
    var btn = e.target.closest && e.target.closest("#notif-read-all");
    if (btn) { e.preventDefault(); e.stopImmediatePropagation(); toast(message); }
  }, true);
})();
