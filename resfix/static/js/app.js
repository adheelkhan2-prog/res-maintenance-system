// ResFix front-end behaviour. Plain JavaScript, no inline handlers (the Content-Security-Policy forbids them).
(function () {
  "use strict";

  var csrfToken = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

  function api(url, options) {
    options = options || {};
    options.headers = Object.assign({ "Accept": "application/json", "X-CSRFToken": csrfToken }, options.headers || {});
    options.credentials = "same-origin";
    return fetch(url, options).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    });
  }

  // ---- theme toggle -----------------------------------------------------------
  function setThemeIcon() {
    var dark = document.documentElement.getAttribute("data-bs-theme") === "dark";
    $all("#theme-toggle i").forEach(function (i) { i.className = dark ? "bi bi-sun" : "bi bi-moon-stars"; });
  }
  $all("#theme-toggle").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var next = document.documentElement.getAttribute("data-bs-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-bs-theme", next);
      try { localStorage.setItem("resfix-theme", next); } catch (e) { /* ignore */ }
      setThemeIcon();
    });
  });
  setThemeIcon();

  // ---- client-side validation ----------------------------------------------------
  var PASSWORD_HINT = "At least 8 characters with an uppercase letter, a lowercase letter and a number.";

  function passwordScore(pw) {
    var score = 0;
    if (pw.length >= 8) score++;
    if (pw.length >= 12) score++;
    if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) score++;
    if (/[0-9]/.test(pw)) score++;
    if (/[^A-Za-z0-9]/.test(pw)) score++;
    return score;
  }

  function customCheck(input) {
    input.setCustomValidity("");
    if (input.dataset.strength && input.value) {
      if (input.value.length < 8 || !/[A-Z]/.test(input.value) || !/[a-z]/.test(input.value) || !/[0-9]/.test(input.value)) {
        input.setCustomValidity(PASSWORD_HINT);
      }
    }
    if (input.dataset.match) {
      var other = document.getElementById(input.dataset.match);
      if (other && input.value !== other.value) input.setCustomValidity("Passwords don't match.");
    }
    if (input.type === "file" && input.files) {
      var max = parseInt(input.dataset.maxFiles || "0", 10);
      var bytes = parseInt(input.dataset.maxBytes || "0", 10);
      var total = 0;
      for (var i = 0; i < input.files.length; i++) {
        total += input.files[i].size;
        if (!/^image\/(jpeg|png|gif|webp)$/.test(input.files[i].type)) input.setCustomValidity("Only JPG, PNG, GIF or WebP photos.");
      }
      if (max && input.files.length > max) input.setCustomValidity("You can attach up to " + max + " photos.");
      if (bytes && total > bytes) input.setCustomValidity("Photos must be smaller than 5 MB in total.");
    }
    if (input.validity.patternMismatch && input.dataset.msg) input.setCustomValidity(input.dataset.msg);
  }

  function showError(input) {
    var feedback = input.parentNode.querySelector(".invalid-feedback.js-feedback");
    if (!input.checkValidity()) {
      if (!feedback) {
        feedback = document.createElement("div");
        feedback.className = "invalid-feedback js-feedback";
        input.insertAdjacentElement("afterend", feedback);
      }
      feedback.textContent = input.validationMessage;
    } else if (feedback) {
      feedback.remove();
    }
  }

  $all("form.needs-validation").forEach(function (form) {
    var fields = $all("input, select, textarea", form);
    fields.forEach(function (input) {
      ["input", "change", "blur"].forEach(function (ev) {
        input.addEventListener(ev, function () {
          customCheck(input);
          if (form.classList.contains("was-validated")) showError(input);
          if (input.dataset.strength) updateStrength(input);
        });
      });
    });
    form.addEventListener("submit", function (event) {
      fields.forEach(customCheck);
      if (!form.checkValidity()) {
        event.preventDefault();
        event.stopPropagation();
        form.classList.add("was-validated");
        fields.forEach(showError);
        var first = form.querySelector(":invalid");
        if (first) first.focus();
      }
    });
  });

  function updateStrength(input) {
    var bar = $("#strength-bar");
    if (!bar) return;
    var score = passwordScore(input.value);
    bar.className = "strength-bar s" + score;
    bar.parentNode.setAttribute("title", ["", "Weak", "Weak", "Fair", "Good", "Strong"][score] || "");
  }

  // ---- residence -> room list ------------------------------------------------------
  $all("[data-rooms-url]").forEach(function (select) {
    var target = document.getElementById(select.dataset.roomTarget);
    select.addEventListener("change", function () {
      if (!target) return;
      target.innerHTML = '<option value="0">Loading…</option>';
      if (!select.value || select.value === "0") { target.innerHTML = '<option value="0">Choose your residence first</option>'; return; }
      api(select.dataset.roomsUrl + encodeURIComponent(select.value)).then(function (rooms) {
        target.innerHTML = "";
        var first = document.createElement("option");
        first.value = "0"; first.textContent = rooms.length ? "Choose your room" : "No rooms set up yet";
        target.appendChild(first);
        rooms.forEach(function (r) {
          var o = document.createElement("option");
          o.value = r.id; o.textContent = r.label;
          target.appendChild(o);
        });
      }).catch(function () { target.innerHTML = '<option value="0">Could not load rooms</option>'; });
    });
  });

  // ---- request form -------------------------------------------------------------
  var requestForm = $("#request-form");
  if (requestForm) {
    var note = $("#emergency-note");
    $all('input[name="priority"]', requestForm).forEach(function (r) {
      r.addEventListener("change", function () { note.classList.toggle("d-none", r.value !== "emergency" || !r.checked); });
      if (r.checked && r.value === "emergency") note.classList.remove("d-none");
    });
    var common = $("#common-area");
    var detail = $("#location_detail");
    $all('input[name="location_type"]', requestForm).forEach(function (r) {
      r.addEventListener("change", function () {
        var isCommon = r.value === "common" && r.checked;
        if (r.checked) {
          common.classList.toggle("d-none", !isCommon);
          detail.required = isCommon;
        }
      });
      if (r.checked && r.value === "common") detail.required = true;
    });
    var photos = $("#photos");
    var previews = $("#photo-previews");
    if (photos && previews) {
      photos.addEventListener("change", function () {
        previews.innerHTML = "";
        Array.prototype.slice.call(photos.files, 0, 3).forEach(function (file) {
          if (!/^image\//.test(file.type)) return;
          var img = document.createElement("img");
          img.alt = file.name;
          img.src = URL.createObjectURL(file);
          img.onload = function () { URL.revokeObjectURL(img.src); };
          previews.appendChild(img);
        });
      });
    }
  }

  // character counters
  $all("textarea[data-counter]").forEach(function (ta) {
    var counter = document.createElement("div");
    counter.className = "form-text text-end char-counter";
    ta.parentNode.appendChild(counter);
    function update() { counter.textContent = ta.value.length + " / " + ta.maxLength; }
    ta.addEventListener("input", update);
    update();
  });

  // ---- confirmations, copy, print -----------------------------------------------------
  $all("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (!window.confirm(form.dataset.confirm)) e.preventDefault();
    });
  });
  $all("[data-copy]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var input = $(btn.dataset.copy);
      input.select();
      (navigator.clipboard ? navigator.clipboard.writeText(input.value) : Promise.resolve(document.execCommand("copy")))
        .then(function () { btn.textContent = "Copied"; });
    });
  });
  $all("[data-print]").forEach(function (btn) { btn.addEventListener("click", function () { window.print(); }); });

  // ---- notifications ---------------------------------------------------------------
  var bell = $("#notif-button");
  if (bell) {
    var badge = $("#notif-count");
    var list = $("#notif-list");

    var setCount = function (n) {
      badge.textContent = n > 99 ? "99+" : n;
      badge.classList.toggle("d-none", !n);
      bell.setAttribute("aria-label", n ? "Notifications, " + n + " unread" : "Notifications");
    };

    var render = function (data) {
      setCount(data.unread);
      list.innerHTML = "";
      if (!data.items.length) {
        list.innerHTML = '<p class="text-body-secondary small p-3 mb-0">You are all caught up.</p>';
        return;
      }
      data.items.forEach(function (n) {
        var a = document.createElement("a");
        a.href = n.url;
        a.className = "notif-item" + (n.read ? "" : " unread");
        var msg = document.createElement("div");
        msg.textContent = n.message; // textContent, never innerHTML: no XSS from message text
        var when = document.createElement("div");
        when.className = "small text-body-secondary";
        when.textContent = new Date(n.at).toLocaleString("en-ZA", { dateStyle: "medium", timeStyle: "short" });
        a.appendChild(msg); a.appendChild(when);
        list.appendChild(a);
      });
    };

    var load = function () { return api(bell.dataset.feed).then(render).catch(function () { /* offline: keep old */ }); };
    bell.addEventListener("show.bs.dropdown", load);
    $("#notif-read-all").addEventListener("click", function (e) {
      e.preventDefault();
      e.stopPropagation();
      api(this.dataset.url, { method: "POST" }).then(function () { setCount(0); load(); });
    });
    // refresh the unread count every minute while the tab is visible
    setInterval(function () {
      if (document.visibilityState === "visible") api(bell.dataset.feed).then(function (d) { setCount(d.unread); }).catch(function () {});
    }, 60000);
  }
})();
