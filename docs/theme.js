(function () {
  var d = document.documentElement;
  try { var t = localStorage.getItem("theme"); if (t) d.dataset.theme = t; } catch (e) {}
  document.addEventListener("DOMContentLoaded", function () {
    var b = document.getElementById("theme"); if (!b) return;
    b.addEventListener("click", function () {
      var dark = d.dataset.theme ? d.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
      var n = dark ? "light" : "dark"; d.dataset.theme = n;
      try { localStorage.setItem("theme", n); } catch (e) {}
    });
  });
})();
