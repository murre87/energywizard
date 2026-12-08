/* Delade grundfunktioner för både webdashboard och ewapp (HTML-escapning, 24h-tidsfält, localStorage och dygnsfärger). */
(function (global) {
  "use strict";

  function esc(x) {
    return String(x == null ? "" : x).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function normTid(v) {
    var d = String(v == null ? "" : v).replace(/\D/g, "");
    if (!d) return "";
    var h, m;
    if (d.length <= 2) {
      h = +d;
      m = 0;
    } else if (d.length === 3) {
      h = +d[0];
      m = +d.slice(1);
    } else {
      h = +d.slice(0, 2);
      m = +d.slice(2, 4);
    }
    if (h > 23 || m > 59) return null;
    return String(h).padStart(2, "0") + ":" + String(m).padStart(2, "0");
  }

  function bindHhmmInputs(doc) {
    doc = doc || global.document;
    if (!doc || doc.__ewHhmmBound) return;
    doc.__ewHhmmBound = true;
    doc.addEventListener("focusin", function (e) {
      var t = e.target;
      if (t && t.classList && t.classList.contains("hhmm")) t.dataset.prev = t.value;
    });
    doc.addEventListener("input", function (e) {
      var t = e.target;
      if (!t || !t.classList || !t.classList.contains("hhmm")) return;
      var d = t.value.replace(/\D/g, "").slice(0, 4);
      t.value = d.length > 2 ? d.slice(0, 2) + ":" + d.slice(2) : d;
    });
    doc.addEventListener("change", function (e) {
      var t = e.target;
      if (!t || !t.classList || !t.classList.contains("hhmm")) return;
      var n = normTid(t.value);
      if (n === null) {
        t.value = t.dataset.prev || "";
        return;
      }
      if (n !== t.value) t.value = n;
    }, true);
  }

  function storageGet(k, def) {
    try {
      var v = global.localStorage.getItem(k);
      return v == null ? def : v;
    } catch (e) {
      return def;
    }
  }

  function storageSet(k, v) {
    try {
      global.localStorage.setItem(k, v);
    } catch (e) { /* privat läge */ }
  }

  function applyAmbientTheme(doc) {
    doc = doc || global.document;
    if (!doc || !doc.documentElement) return;
    var de = doc.documentElement;
    var h = new Date().getHours();
    var tod = h >= 5 && h < 10 ? "morning" : h >= 10 && h < 16 ? "day" : h >= 16 && h < 21 ? "evening" : "night";
    var glass = storageGet("ew_glass", "1");
    var amb = storageGet("ew_ambient", "1");
    if (glass !== "0") de.setAttribute("data-glass", "1");
    else de.removeAttribute("data-glass");
    if (amb !== "0") {
      de.setAttribute("data-ambient", "1");
      de.setAttribute("data-tod", tod);
    } else {
      de.removeAttribute("data-ambient");
      de.removeAttribute("data-tod");
    }
  }

  global.EWCommon = {
    esc: esc,
    normTid: normTid,
    bindHhmmInputs: bindHhmmInputs,
    storageGet: storageGet,
    storageSet: storageSet,
    applyAmbientTheme: applyAmbientTheme,
  };
})(typeof window !== "undefined" ? window : globalThis);
