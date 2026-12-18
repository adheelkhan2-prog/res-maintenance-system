document.addEventListener("DOMContentLoaded", function () {
  var el = document.getElementById("printed");
  if (el) el.textContent = new Date().toLocaleString("en-ZA");
  window.print();
});
