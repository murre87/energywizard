// #953 Verifiering A före skarp styrning — "Stämmer detta?"
// Skarp-knappen sitter alltid uppe till höger. I skuggläge är den gråad men
// tryckbar: tryck öppnar verifieringen (14 poster, Mäter/Styr/Skydd & avtal)
// och startknappen tänds först när allt bekräftats. Kvitto visar vad som sparas.
// Egen fil så den inte krockar med resten av WD (månadsrapporten byggs parallellt).
(function () {
  "use strict";
  var state = null; // {items, answers:{}, paused, data}

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function tr(s) { return window.I18N && I18N.tr ? I18N.tr(s) : s; }

  function overlay() {
    var el = document.getElementById("verifyoverlay");
    if (!el) {
      el = document.createElement("div");
      el.id = "verifyoverlay";
      el.hidden = true;
      el.setAttribute("role", "dialog");
      el.setAttribute("aria-modal", "true");
      el.setAttribute("aria-label", tr("Verifiering före skarp styrning"));
      document.body.appendChild(el);
      el.addEventListener("click", function (e) { if (e.target === el) close(); });
    }
    return el;
  }
  function close() { var el = overlay(); el.hidden = true; el.innerHTML = ""; state = null; }

  function confirmedCount() {
    return state.items.filter(function (i) { return state.answers[i.id] === "yes"; }).length;
  }

  function renderReceipt(rec, items) {
    var when = rec && rec.ts ? new Date(rec.ts * 1000).toLocaleString("sv-SE") : "";
    var rows = items.map(function (i) {
      return "<div><span>" + esc(tr(i.confirmed_as)) + "</span><b>✓</b></div>";
    }).join("");
    overlay().innerHTML =
      '<div class="verifybox"><button type="button" class="vclose" data-v="close" aria-label="' +
      esc(tr("Stäng")) + '">✕</button>' +
      '<div class="vreceipt"><div class="vseal">✓</div>' +
      "<h2>" + esc(tr("Verifierat — skarp styrning är på")) + "</h2>" +
      '<p class="vsub">' + esc(tr("Verifieringen sparades")) + (when ? " " + esc(when) : "") +
      " " + esc(tr("tillsammans med era svar. Ändras utrustningen frågar vi igen om det nya.")) + "</p>" +
      '<div class="vlist">' + rows + "</div>" +
      '<button type="button" class="vstart" data-v="close">' + esc(tr("Klart")) + "</button>" +
      "</div></div>";
    bind();
  }

  function render() {
    var d = state.data, items = state.items;
    var left = items.length - confirmedCount();
    var blocking = items.some(function (i) { return i.blocking; });
    var ready = left === 0 && !state.paused && !blocking && !d.forced_by_env;
    var lastGroup = null, rows = "";
    items.forEach(function (item) {
      if (item.group !== lastGroup) {
        lastGroup = item.group;
        rows += '<div class="vgroup">' + esc(tr(item.group)) +
          "<small>" + esc(tr(item.group_note || "")) + "</small></div>";
      }
      var yes = state.answers[item.id] === "yes";
      rows += '<div class="vrow' + (yes ? " ok" : item.warn ? " warn" : "") + '">' +
        "<b>" + esc(tr(item.title)) + "</b>" +
        '<div class="vdesc">' + esc(tr(item.desc)) + "</div>" +
        (item.warn && !yes ? '<div class="vwarn">' + esc(tr(item.warn_note)) + "</div>" : "") +
        (item.id === "komfort" && state.comfort && !yes
          ? (function () {
              var c = (state.data && state.data.comfort) || {};
              var lo = c.indoor_min != null ? c.indoor_min : 19;
              var hi = c.indoor_max != null ? c.indoor_max : 22.5;
              var water = c.water_min != null ? c.water_min : 40;
              var when = c.car_time || "07:00";
              return '<div class="vactions" style="flex-wrap:wrap;align-items:center;gap:8px">' +
                '<label>' + esc(tr("Lägsta innetemperatur")) + ' <input type="number" id="vcomfortmin" step="0.5" min="15" max="23" value="' + esc(lo) + '" style="width:72px"> °C</label>' +
                '<label>' + esc(tr("Högsta innetemperatur")) + ' <input type="number" id="vcomfortmax" step="0.5" min="19" max="27" value="' + esc(hi) + '" style="width:72px"> °C</label>' +
                '<label>' + esc(tr("Lägsta varmvatten")) + ' <input type="number" id="vcomfortwater" step="1" min="40" max="60" value="' + esc(water) + '" style="width:72px"> °C</label>' +
                '<label>' + esc(tr("Bilen klar")) + ' <input type="text" id="vcomforttime" inputmode="numeric" maxlength="5" placeholder="TT:MM" autocomplete="off" value="' + esc(when) + '" style="width:72px"></label>' +
                '<button type="button" class="vbtn yes" data-v="comfort-save">' + esc(tr("Spara gränser")) + "</button></div>";
            })()
          : yes
          ? '<div class="vdone">✓ ' + esc(tr("Bekräftat")) + "</div>"
          : '<div class="vactions">' +
            (item.blocking ? "" :
              '<button type="button" class="vbtn yes" data-v="yes" data-id="' + esc(item.id) + '">' +
              esc(tr(item.yes_label)) + "</button>") +
            '<button type="button" class="vbtn no" data-v="no" data-id="' + esc(item.id) + '">' +
            esc(tr(item.no_label)) + "</button></div>") +
        "</div>";
    });
    var hint = d.forced_by_env
      ? tr("Skuggläget är påslaget med SHADOW_MODE i miljön och kan inte stängas av härifrån.")
      : blocking
        ? tr("Något blockerar skarp styrning — se den gula raden ovan.")
        : state.paused
          ? tr("Rätta det som inte stämde, så kan ni fortsätta.")
          : ready
            ? tr("Allt bekräftat. Verifieringen sparas med datum och era svar.")
            : left + " " + tr(left === 1 ? "sak kvar att bekräfta." : "saker kvar att bekräfta.");
    overlay().innerHTML =
      '<div class="verifybox"><button type="button" class="vclose" data-v="close" aria-label="' +
      esc(tr("Stäng")) + '">✕</button>' +
      "<h2>" + esc(tr("Innan vi börjar styra — stämmer detta?")) + "</h2>" +
      '<p class="vsub">' + esc(tr("EnergyWizard har hittat utrustningen nedan. Bekräfta varje sak, " +
        "så vet vi att styrningen bygger på rätt uppgifter. Tills dess kör vi bara i skuggläge " +
        "och rör ingenting. Säkringsskyddet är alltid på, även i skuggläge.")) + "</p>" +
      (state.paused
        ? '<div class="vpaused"><b>' + esc(tr("Verifieringen är pausad")) + "</b><br>" +
          esc(tr(state.paused)) +
          '<div class="vactions"><button type="button" class="vbtn no" data-v="resume">' +
          esc(tr("Tillbaka till listan")) + "</button>" +
          '<button type="button" class="vbtn yes" data-v="settings">' +
          esc(tr("Öppna Inställningar")) + "</button></div></div>"
        : "") +
      rows +
      '<button type="button" class="vstart" data-v="activate"' + (ready ? "" : " disabled") + ">" +
      esc(tr("Starta skarp styrning")) + "</button>" +
      '<p class="vhint">' + esc(hint) + "</p></div>";
    bind();
  }

  function bind() {
    overlay().querySelectorAll("[data-v]").forEach(function (btn) {
      btn.onclick = function () { act(btn.dataset.v, btn.dataset.id, btn); };
    });
  }

  function act(action, id, btn) {
    if (action === "close") return close();
    if (!state) return;
    if (action === "yes") {
      state.answers[id] = "yes"; state.paused = null; render();
      // Spara direkt server-side: valen ska kommas ihåg om man går ut och in igen.
      fetch("api/verification/draft", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ answers: Object.keys(state.answers).filter(function (k) {
          return state.answers[k] === "yes"; }) })
      }).catch(function () {});
    }
    else if (action === "no" && id === "komfort") {
      // Komfortgränser ska gå att välja direkt här, oavsett värmepump (Emil 2026-12-16).
      state.comfort = true; state.paused = null; render();
    }
    else if (action === "comfort-save") {
      var lo = parseFloat(document.getElementById("vcomfortmin").value);
      var hi = parseFloat(document.getElementById("vcomfortmax").value);
      var water = parseFloat(document.getElementById("vcomfortwater").value);
      var when = (document.getElementById("vcomforttime").value || "").trim();
      btn.disabled = true;
      fetch("api/verification/comfort", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ indoor_min: lo, indoor_max: hi, water_min: water, car_time: when })
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error(j.error || j.detail || ("HTTP " + r.status));
          return j;
        });
      }).then(function (j) {
        state.data.comfort = j;
        state.comfort = false;
        act("yes", "komfort", btn);
      }).catch(function (e) {
        btn.disabled = false;
        var note = document.getElementById("vcomforterr");
        if (!note) {
          note = document.createElement("div");
          note.id = "vcomforterr";
          note.className = "vwarn";
          btn.parentNode.appendChild(note);
        }
        note.textContent = e.message;
        if (window.toast) window.toast(e.message);
      });
    }
    else if (action === "no") {
      var item = state.items.filter(function (i) { return i.id === id; })[0];
      state.paused = item ? item.fix_text : "";
      render();
      overlay().scrollTop = 0;
    } else if (action === "resume") { state.paused = null; render(); }
    else if (action === "settings") {
      close();
      if (typeof window.openPage === "function") window.openPage("installningar");
    } else if (action === "activate") {
      btn.disabled = true;
      var answers = state.items.filter(function (i) { return state.answers[i.id] === "yes"; })
        .map(function (i) { return i.id; });
      fetch("api/verification/activate", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ answers: answers })
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error(j.error || j.detail || ("HTTP " + r.status));
          return j;
        });
      }).then(function (j) {
        var items = state.items;
        state = null;
        renderReceipt(j.receipt, items);
        refreshButton();
        var slot = document.getElementById("shadowslot");
        if (slot) slot.innerHTML = "";
        if (typeof window.toast === "function") window.toast("Skarp styrning är nu på!");
      }).catch(function (e) {
        btn.disabled = false;
        if (typeof window.toast === "function") window.toast(e.message);
      });
    }
  }

  function open() {
    fetch("api/verification", { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (d) {
        state = { data: d, items: d.items || [], answers: {}, paused: null };
        (d.draft_answers || []).forEach(function (id) { state.answers[id] = "yes"; });
        overlay().hidden = false;
        overlay().scrollTop = 0;
        if (!d.active && d.verified && d.receipt) renderReceipt(d.receipt, state.items);
        else render();
      })
      .catch(function (e) {
        if (typeof window.toast === "function") window.toast(e.message);
      });
  }

  function refreshButton() {
    var btn = document.getElementById("sharpbtn");
    if (!btn) return;
    fetch("api/verification", { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d) return;
        btn.hidden = false;
        btn.classList.toggle("shadow", !!d.active);
        btn.textContent = d.active ? "⚡ " + tr("Skarp styrning") : "⚡ " + tr("Skarp styrning på");
        btn.title = d.active
          ? tr("Skuggläge — tryck för att verifiera och starta skarp styrning")
          : tr("Skarp styrning är på — tryck för att se verifieringen");
        btn.setAttribute("aria-label", btn.title);
      }).catch(function () {});
  }

  function init() {
    var btn = document.getElementById("sharpbtn");
    if (btn) btn.onclick = open;
    refreshButton();
    // Skuggläget kan ändras från Inställningar: håll knappen aktuell utan att störa.
    setInterval(function () {
      var shell = document.getElementById("shell");
      if (shell && shell.classList.contains("on") && overlay().hidden) refreshButton();
    }, 30000);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();

  window.openVerification = open;
  window.refreshSharpButton = refreshButton;
})();
