// #953 Verifiering A före skarp styrning — "Stämmer detta?"
// Skarp-knappen sitter alltid uppe till höger. I skuggläge är den gråad men
// tryckbar: tryck öppnar verifieringen (14 poster, Mäter/Styr/Skydd & avtal)
// och startknappen tänds först när allt bekräftats. Kvitto visar vad som sparas.
// Egen fil så den inte krockar med resten av WD (månadsrapporten byggs parallellt).
(function () {
  "use strict";
  var state = null; // {items, answers:{}, paused, data, probing}
  var probeTimer = null;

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
  function close() {
    var el = overlay(); el.hidden = true; el.innerHTML = ""; state = null;
    if (probeTimer) { clearTimeout(probeTimer); probeTimer = null; }
  }

  function confirmedCount() {
    return state.items.filter(function (i) { return state.answers[i.id] === "yes"; }).length;
  }

  function renderReceipt(rec, items) {
    var when = rec && rec.ts ? new Date(rec.ts * 1000).toLocaleString((((window.I18N && window.I18N.locale) || "sv-SE"))) : "";
    var rows = items.map(function (i) {
      return "<div><span>" + esc(tr(i.confirmed_as)) + "</span><b>✓</b></div>";
    }).join("");
    var probe = (rec && rec.probe) || null;
    var probeRows = "";
    if (probe) {
      probeRows = (probe.passed || []).map(function (r) {
        return "<div><span>" + esc(tr("Provskrivning")) + ": " + esc(tr(r.name)) +
          "</span><b>✓</b></div>";
      }).join("") + (probe.skipped || []).map(function (r) {
        return "<div><span>" + esc(tr("Kunde inte provas")) + ": " + esc(tr(r.name)) +
          " — " + esc(tr(r.note)) + "</span><b>–</b></div>";
      }).join("") + (probe.read_fails || []).map(function (r) {
        return "<div><span>" + esc(tr("Läsfel")) + ": " + esc(tr(r.device || "")) +
          " — " + esc(tr(r.note)) + "</span><b>!</b></div>";
      }).join("") + (probe.no_probe
        ? "<div><span>" + esc(tr("Ingen provskrivning finns för den här utrustningen.")) +
          "</span><b>–</b></div>" : "");
    }
    overlay().innerHTML =
      '<div class="verifybox"><button type="button" class="vclose" data-v="close" aria-label="' +
      esc(tr("Stäng")) + '">✕</button>' +
      '<div class="vreceipt"><div class="vseal">✓</div>' +
      "<h2>" + esc(tr("Verifierat — skarp styrning är på")) + "</h2>" +
      '<p class="vsub">' + esc(tr("Verifieringen sparades")) + (when ? " " + esc(when) : "") +
      " " + esc(tr("tillsammans med era svar. Ändras utrustningen frågar vi igen om det nya.")) + "</p>" +
      '<div class="vlist">' + rows + probeRows + "</div>" +
      '<button type="button" class="vstart" data-v="close">' + esc(tr("Klart")) + "</button>" +
      "</div></div>";
    bind();
  }

  // #980: Ändra gränser öppnar redigering direkt i kortet — lägsta inne,
  // lägsta varmvatten och bilens klockslag, förifyllt med det som gäller nu
  // och även utan registrerad värmepump/bil. Fälten wrappar, ingen
  // horisontell scroll på mobil.
  function comfortEditorHtml() {
    var c = (state.data && state.data.comfort) || {};
    var num = function (id, label, value, step, min, max) {
      return '<label style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">' +
        esc(tr(label)) + ' <input type="number" id="' + id + '" step="' + step +
        '" min="' + min + '" max="' + max + '" value="' + esc(value) +
        '" style="width:88px"> °C</label>';
    };
    return '<div class="vactions" style="flex-wrap:wrap;align-items:center;gap:10px">' +
      num("vcomfortmin", "Lägsta innetemperatur", c.indoor_min != null ? c.indoor_min : 19, "0.5", "15", "23") +
      num("vcomfortmax", "Högsta innetemperatur", c.indoor_max != null ? c.indoor_max : 22.5, "0.5", "19", "27") +
      num("vcomfortwater", "Lägsta varmvatten", c.hot_water_min != null ? c.hot_water_min : 40, "1", "35", "60") +
      num("vcomfortthermal", "Högsta varmvatten vid minuspris",
          c.hot_water_thermal_max != null ? c.hot_water_thermal_max : 60, "1", "40", "65") +
      '<label style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">' +
      '<input type="checkbox" id="vcomfortthermalon"' +
      (c.hot_water_thermal === false ? "" : " checked") + "> " +
      esc(tr("Lagra varmvatten vid minuspris och solöverskott")) + "</label>" +
      '<label style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">' +
      esc(tr("Bilen klar senast kl")) +
      ' <input type="text" inputmode="numeric" maxlength="5" placeholder="TT:MM" id="vcomfortcar" value="' +
      esc(c.car_ready_time || "07:00") + '" style="width:5.6em;text-align:center"></label>' +
      comfortCarsHtml() +
      '<button type="button" class="vbtn yes" data-v="comfort-save">' + esc(tr("Spara gränser")) + "</button>" +
      '<button type="button" class="vbtn no" data-v="comfort-cancel">' + esc(tr("Avbryt")) + "</button></div>";
  }

  // Punkt 11: bekräftelsekortet visar bilarnas faktiska scheman.
  // Bara klockslaget ändras för bilar som redan har ett påslaget
  // schema; dagar, SOC och på/av rörs aldrig, och ingen bil utan
  // schema får ett nytt på köpet.
  function comfortCarsHtml() {
    var cars = ((state.data && state.data.comfort) || {}).cars || [];
    if (!cars.length) return "";
    // Veckodagar på valt språk (2024-01-01 var en måndag), aldrig hårdkodad svenska.
    var days = [0, 1, 2, 3, 4, 5, 6].map(function (i) {
      return new Intl.DateTimeFormat(((window.I18N && window.I18N.locale) || "sv-SE"),
        { weekday: "short" }).format(new Date(2024, 0, 1 + i));
    });
    var rows = cars.map(function (car) {
      var sched = car.schedule || [];
      if (!sched.length) {
        return "<div>" + esc(car.name || car.id) + ": " +
          esc(tr("inget laddschema - inget skapas här")) + "</div>";
      }
      return sched.map(function (s) {
        var ds = (s.days || []).map(function (d) { return days[d] || d; }).join(", ");
        return "<div>" + esc(car.name || car.id) + ": " + esc(ds) + " " +
          esc(s.time || "") + " · " + esc(s.soc == null ? "–" : s.soc) + " % · " +
          esc(tr(s.enabled ? "på" : "av")) + "</div>";
      }).join("");
    }).join("");
    return '<div class="vdesc" style="flex-basis:100%">' + rows +
      "<div>" + esc(tr("Bara klockslaget ovan ändras, och bara för påslagna scheman. Dagar och laddnivå (SOC) behålls som de är.")) +
      "</div></div>";
  }

  // Entitetshälsa A: en rad per vald entitet på sitt kort — konkret värde
  // och hälsa (frisk/varning/blockerar). Klartexten står i varningsraden.
  function healthHtml(item) {
    if (!item.health || !item.health.length) return "";
    var rows = item.health.map(function (h) {
      var word = h.status === "ok" ? tr("Frisk")
        : h.status === "blocking" ? tr("Blockerar") : tr("Varning");
      return '<div class="vhealth ' + esc(h.status) + '"><span>' +
        esc(tr(h.label)) + ": <b>" + esc(h.value_text) + "</b></span>" +
        '<span class="vhword">' + esc(word) + "</span></div>";
    }).join("");
    return '<div class="vhealths">' + rows + "</div>";
  }

  function healthProblem(item) {
    return (item.health || []).some(function (h) { return h.status !== "ok"; });
  }

  // Säkringsväljaren i kortet: standardvärdet ingen valt blockerar tills
  // storleken valts här (samma mönster som Ändra gränser, #980).
  function fuseEditorHtml() {
    var f = (state.data && state.data.fuse) || {};
    var sizes = f.sizes || [16, 20, 25, 32, 35, 40, 50, 63];
    return '<div class="vactions" style="flex-wrap:wrap;align-items:center;gap:8px">' +
      '<span>' + esc(tr("Storleken som sitter i elcentralen:")) + "</span>" +
      sizes.map(function (a) {
        return '<button type="button" class="vbtn ' + (Number(f.a) === a ? "yes" : "no") +
          '" style="flex:0 1 auto;min-width:76px" data-v="fuse-size" data-id="' + a + '">' +
          a + " A</button>";
      }).join("") +
      '<button type="button" class="vbtn no" style="flex:0 1 auto" data-v="fuse-cancel">' +
      esc(tr("Avbryt")) + "</button></div>";
  }


  // Topp 3 punkt 3: verifieringen körs automatiskt i bakgrunden under
  // skuggläge. Grönt = inget blockerar och ingen varning väntar på
  // användarens ögon; då räcker ett skarpt-tryck, och provskrivningen
  // (skriv, läs tillbaka, återställ) ingår i det trycket.
  function backgroundHtml() {
    var d = state.data, bg = d.background || null;
    if (!d.active || !bg) return "";
    var probe = d.probe || null;
    var failed = probe && probe.state === "failed" ? probe : null;
    var html = "";
    if (failed) {
      var steps = (failed.failed || []).concat(failed.skipped || []).map(function (r) {
        return "<div>" + (r && failed.failed.indexOf(r) >= 0 ? "❌ " : "– ") +
          "<b>" + esc(tr(r.name)) + "</b> " + esc(tr(r.note)) + "</div>";
      }).join("");
      html += '<div class="vpaused"><b>' + esc(tr("Provskrivningen gick inte igenom")) +
        "</b><br>" + esc(tr(failed.error || "")) + steps +
        '<div class="vactions"><button type="button" class="vbtn no" data-sendlog>' +
        esc(tr("Skicka felrapport")) + "</button></div></div>";
    }
    if (bg.state === "green") {
      var tests = (d.probe_tests || []).map(function (t) { return tr(t.label); });
      html += '<div class="vrow ok"><b>✓ ' +
        esc(tr("Verifieringen är grön")) + "</b>" +
        '<div class="vdesc">' + esc(tr("EnergyWizard har kontrollerat allt i bakgrunden under skuggläget. Tryck skarpt när du vill — provskrivningen ingår i trycket: styrningen provas, läses tillbaka och sätts tillbaka, och skarp styrning slås på först när provet är grönt.")) + "</div>" +
        (bg.auto_ok || []).map(function (r) {
          return '<div class="vdesc">✓ <b>' + esc(tr(r.title)) + "</b> — " +
            esc(tr(r.desc)) + "</div>";
        }).join("") +
        (tests.length
          ? '<div class="vdesc">' + esc(tr("Provas vid skarpt-trycket")) + ": " +
            esc(tests.join("; ")) + "</div>"
          : '<div class="vdesc">' + esc(tr("Ingen provskrivning finns för den här utrustningen.")) + "</div>") +
        "</div>";
    } else {
      var waiting = (bg.blocked || []).concat(bg.attention || []);
      html += '<div class="vrow warn"><b>' +
        esc(tr(bg.state === "blocked"
          ? "Verifieringen är inte grön än — något blockerar"
          : "Verifieringen väntar på dina ögon")) + "</b>" +
        waiting.map(function (r) {
          return '<div class="vdesc"><b>' + esc(tr(r.title)) + "</b>" +
            (r.warn_note ? " — " + esc(tr(r.warn_note)) : "") + "</div>";
        }).join("") +
        '<div class="vdesc">' + esc(tr("Resten är redan kontrollerat i bakgrunden. När det här är rättat eller bekräftat blir verifieringen grön och du trycker bara skarpt.")) + "</div></div>";
    }
    return html;
  }

  function probingHtml() {
    return '<div class="verifybox"><button type="button" class="vclose" data-v="close" aria-label="' +
      esc(tr("Stäng")) + '">✕</button>' +
      "<h2>" + esc(tr("Provskrivning pågår")) + "</h2>" +
      '<p class="vsub">' + esc(tr("EnergyWizard provar styrningen, läser tillbaka och sätter tillbaka allt den ändrat. Det tar några minuter. Skarp styrning slås på först när provet är grönt — misslyckas det blir skuggläget kvar och du ser varför här. Du kan stänga den här rutan under tiden.")) + "</p>" +
      '<p class="vhint">⏳ ' + esc(tr("Provar…")) + "</p></div>";
  }

  function pollProbe() {
    if (probeTimer) clearTimeout(probeTimer);
    probeTimer = setTimeout(function () {
      if (!state || !state.probing) return;
      fetch("api/verification", { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) {
          if (!state || !state.probing) return;
          if (!d) { pollProbe(); return; }
          var probe = d.probe || {};
          if (probe.state === "passed" || (!d.active && d.verified)) {
            var items = d.items || state.items;
            state = null;
            renderReceipt(probe.receipt || d.receipt, items);
            refreshButton();
            if (typeof window.toast === "function")
              window.toast(tr("Provskrivningen är grön — skarp styrning är nu på!"));
          } else if (probe.state === "failed") {
            state.probing = false;
            state.data = d; state.items = d.items || state.items;
            render();
            refreshButton();
          } else {
            pollProbe();
          }
        })
        .catch(function () { pollProbe(); });
    }, 4000);
  }

  function render() {
    if (state.probing) { overlay().innerHTML = probingHtml(); bind(); return; }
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
        healthHtml(item) +
        (item.warn && !yes ? '<div class="vwarn">' + esc(tr(item.warn_note)) +
          ' <button type="button" class="vbtn no" data-sendlog>' + esc(tr("Skicka felrapport")) + "</button></div>" : "") +
        (item.id === "komfort" && state.comfort && !yes
          ? comfortEditorHtml()
          : item.id === "sakring" && state.fuse && !yes
          ? fuseEditorHtml()
          : yes
          ? '<div class="vdone">✓ ' + esc(tr("Bekräftat")) + "</div>"
          : '<div class="vactions">' +
            (item.blocking ? "" :
              '<button type="button" class="vbtn yes" data-v="yes" data-id="' + esc(item.id) + '">' +
              esc(tr(item.yes_label)) + "</button>") +
            (healthProblem(item) && item.id !== "sakring"
              ? '<button type="button" class="vbtn no" data-v="settings">' +
                esc(tr("Byt entitet")) + "</button>"
              : "") +
            (item.fix_actions || []).map(function (a) {
              return '<button type="button" class="vbtn yes" data-v="sanity" data-id="' +
                esc(item.id) + '" data-action="' + esc(a.id) + '">' +
                esc(tr(a.label)) + "</button>";
            }).join("") +
            '<button type="button" class="vbtn no" data-v="no" data-id="' + esc(item.id) + '">' +
            esc(tr(item.no_label)) + "</button></div>") +
        "</div>";
    });
    var sharp = !d.active;   // skarp styrning redan på: texterna får inte påstå skuggläge
    var hint = d.forced_by_env
      ? tr("Skuggläget är påslaget med SHADOW_MODE i miljön och kan inte stängas av härifrån.")
      : blocking
        ? tr("Något blockerar skarp styrning — se den gula raden ovan.")
        : state.paused
          ? tr("Rätta det som inte stämde, så kan ni fortsätta.")
          : ready
            ? tr(sharp ? "Allt bekräftat. Det nya kvittot sparas med datum och era svar."
                       : "Allt bekräftat. Verifieringen sparas med datum och era svar.")
            : left + " " + tr(left === 1 ? "sak kvar att bekräfta." : "saker kvar att bekräfta.");
    overlay().innerHTML =
      '<div class="verifybox"><button type="button" class="vclose" data-v="close" aria-label="' +
      esc(tr("Stäng")) + '">✕</button>' +
      "<h2>" + esc(tr(sharp ? "Stämmer detta fortfarande?" : "Innan vi börjar styra — stämmer detta?")) + "</h2>" +
      (d.needs_reverification
        ? '<div class="vpaused"><b>' + esc(tr("Utrustningen har ändrats sedan verifieringen")) + "</b><br>" +
          esc(tr("Skarp styrning är på, men kvittot gäller inte längre. Bekräfta listan igen så stämmer den med verkligheten.")) + "</div>"
        : "") +
      '<p class="vsub">' + esc(tr(sharp
        ? "Skarp styrning är på. Bekräfta varje sak igen, så vet vi att styrningen " +
          "bygger på rätt uppgifter. Säkringsskyddet är alltid på."
        : "EnergyWizard har hittat utrustningen nedan. Bekräfta varje sak, " +
          "så vet vi att styrningen bygger på rätt uppgifter. Tills dess kör vi bara i skuggläge " +
          "och rör ingenting. Säkringsskyddet är alltid på, även i skuggläge.")) + "</p>" +
      backgroundHtml() +
      (state.paused
        ? '<div class="vpaused"><b>' + esc(tr("Verifieringen är pausad")) + "</b><br>" +
          esc(tr(state.paused)) +
          '<div class="vactions"><button type="button" class="vbtn no" data-v="resume">' +
          esc(tr("Tillbaka till listan")) + "</button>" +
          '<button type="button" class="vbtn yes" data-v="settings">' +
          esc(tr("Öppna Inställningar")) + "</button></div></div>"
        : "") +
      (d.active && d.background && d.background.state === "green" && !state.paused
        ? '<details><summary style="font-weight:700;cursor:pointer;min-height:44px">' +
          esc(tr("Visa alla poster med värden")) + " ▸</summary>" + rows + "</details>"
        : rows) +
      '<button type="button" class="vstart" data-v="activate"' + (ready ? "" : " disabled") + ">" +
      esc(tr(sharp ? "Bekräfta igen" : "Starta skarp styrning")) + "</button>" +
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
    if (action === "sanity") {
      // Ett tryck rättar: servern räknar om frågan och utför bara den
      // valda åtgärden. Sedan laddas listan om så kortet visar det nya.
      btn.disabled = true;
      fetch("api/verification/sanity", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: id, action: btn.dataset.action })
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error(j.error || ("HTTP " + r.status));
          return j;
        });
      }).then(function (j) {
        if (window.toast) window.toast(tr(j.message || "Klart."));
        open();
      }).catch(function (e) {
        btn.disabled = false;
        if (window.toast) window.toast(tr(e.message));
      });
    }
    else if (action === "yes") {
      var sanityItem = state.items.filter(function (i) { return i.id === id; })[0];
      if (sanityItem && sanityItem.sanity_code && !sanityItem.sanity_confirmed) {
        // Bekräftelsen sparas server-side så givaren/entiteten får
        // användas igen och frågan inte tjatar. Misslyckas det sägs
        // det rakt ut och svaret räknas inte.
        fetch("api/verification/sanity", {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: id, action: "confirm" })
        }).then(function (r) {
          if (!r.ok) throw new Error("HTTP " + r.status);
          sanityItem.sanity_confirmed = true;
        }).catch(function () {
          delete state.answers[id]; render();
          if (window.toast) window.toast(tr("Bekräftelsen kunde inte sparas på servern just nu - den gäller bara på den här skärmen tills du försöker igen."));
        });
      }
      state.answers[id] = "yes"; state.paused = null; render();
      // Spara direkt server-side: valen ska kommas ihåg om man går ut och in igen.
      fetch("api/verification/draft", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ answers: Object.keys(state.answers).filter(function (k) {
          return state.answers[k] === "yes"; }) })
      }).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
      }).catch(function () {
        // Bekräftelsen syns på skärmen men sparades inte på servern:
        // säg det, så kvittot aldrig bygger på en tyst miss.
        if (window.toast) window.toast(tr("Bekräftelsen kunde inte sparas på servern just nu - den gäller bara på den här skärmen tills du försöker igen."));
      });
    }
    else if (action === "no" && id === "komfort") {
      // Komfortgränser ska gå att välja direkt här, oavsett värmepump (Emil 2026-12-16).
      state.comfort = true; state.paused = null; render();
    }
    else if (action === "no" && id === "sakring") {
      // Storleken väljs direkt i kortet — standardvärdet blockerar tills dess.
      state.fuse = true; state.paused = null; render();
    }
    else if (action === "fuse-cancel") { state.fuse = false; render(); }
    else if (action === "fuse-size") {
      var amps = parseFloat(id);
      var postFuse = function (url, body) {
        return fetch(url, { method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body) }).then(function (r) {
            if (!r.ok) return r.json().catch(function () { return {}; }).then(function (j) {
              throw new Error(j.error || j.detail || ("HTTP " + r.status)); });
            return r;
          });
      };
      // Motorns gräns först (settings-action), sedan valet server-side så
      // blockeringen släpper. Misslyckas motorn sparas inget val.
      postFuse("api/settings-action", { key: "fuse_size_a", value: amps })
        .then(function () { return postFuse("api/verification/fuse", { a: amps }); })
        .then(function () { open(); })
        .catch(function (e) { if (window.toast) window.toast(e.message); });
    }
    else if (action === "comfort-cancel") { state.comfort = false; render(); }
    else if (action === "comfort-save") {
      var lo = parseFloat(document.getElementById("vcomfortmin").value);
      var hi = parseFloat(document.getElementById("vcomfortmax").value);
      var water = parseFloat(document.getElementById("vcomfortwater").value);
      var thermalMax = parseFloat(document.getElementById("vcomfortthermal").value);
      var thermalOn = document.getElementById("vcomfortthermalon").checked;
      var carTime = document.getElementById("vcomfortcar").value.trim();
      var post = function (url, body) {
        return fetch(url, { method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body) }).then(function (r) {
            if (!r.ok) return r.json().catch(function () { return {}; }).then(function (j) {
              throw new Error(j.error || j.detail || ("HTTP " + r.status)); });
            return r;
          });
      };
      // Punkt 11+18: spara bara det användaren bekräftat. Bilarnas
      // befintliga scheman behåller dagar/SOC/på-av - bara klockslaget
      // på påslagna scheman följer det valda. Misslyckas något steg
      // markeras ingenting som bekräftat och felet säger vad som hann
      // sparas, aldrig tyst delvis med "Bekräftat".
      var doneSteps = [];
      var step = function (label, fn) {
        return fn().then(function () { doneSteps.push(label); });
      };
      step(tr("komfortgränser"), function () {
        return post("api/verification/comfort", { indoor_min: lo, indoor_max: hi,
          hot_water_min: water, hot_water_thermal_max: thermalMax,
          hot_water_thermal: thermalOn, car_ready_time: carTime }).then(function () {
          // Spara lokalt direkt: senare steg (motorns band) kan falla, men
          // taket och krysset är redan sparade och ska synas vid nästa öppning.
          if (state.data) state.data.comfort = Object.assign({}, state.data.comfort,
            { indoor_min: lo, indoor_max: hi, hot_water_min: water,
              hot_water_thermal_max: thermalMax, hot_water_thermal: thermalOn,
              car_ready_time: carTime });
        });
      })
        .then(function () { return step(tr("högsta innetemperatur"), function () {
          return post("api/settings-action", { key: "indoor_max", value: hi }); }); })
        .then(function () { return step(tr("lägsta innetemperatur"), function () {
          return post("api/settings-action", { key: "indoor_min", value: lo }); }); })
        .then(function () {
          var cars = ((state.data && state.data.comfort) || {}).cars || [];
          var jobs = [];
          cars.forEach(function (car) {
            (car.schedule || []).filter(function (s) { return s.enabled; })
              .forEach(function (s) {
                jobs.push(function () {
                  return step((car.name || car.id), function () {
                    return post("api/schedule", { car: car.id, days: s.days,
                      time: carTime, soc: s.soc, enabled: true });
                  });
                });
              });
          });
          return jobs.reduce(function (p, job) { return p.then(job); }, Promise.resolve());
        })
        .then(function () {
          if (state.data) state.data.comfort = Object.assign({}, state.data.comfort,
            { indoor_min: lo, indoor_max: hi, hot_water_min: water,
              hot_water_thermal_max: thermalMax, hot_water_thermal: thermalOn,
              car_ready_time: carTime });
          state.comfort = false; act("yes", "komfort", btn);
        })
        .catch(function (e) {
          state.comfort = true; render();
          var msg = tr("Kunde inte spara allt") + ": " + e.message + ". " +
            (doneSteps.length
              ? tr("Hann sparas") + ": " + doneSteps.join(", ") + ". " +
                tr("Resten är inte sparat och komforten är inte bekräftad - försök igen.")
              : tr("Inget sparades och komforten är inte bekräftad."));
          if (window.toast) window.toast(msg);
        });
    }
    else if (action === "no") {
      var item = state.items.filter(function (i) { return i.id === id; })[0];
      state.paused = item ? (state.data && !state.data.active && item.fix_text_sharp
        ? item.fix_text_sharp : item.fix_text) : "";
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
        if (j.probing) {
          // Provskrivningen ingår i skarpt-trycket: skarp styrning slås
          // på först när domen är grön, felet visas annars rakt ut.
          state.probing = true;
          render();
          pollProbe();
          return;
        }
        var items = state.items, wasSharp = state.data && !state.data.active;
        state = null;
        renderReceipt(j.receipt, items);
        refreshButton();
        var slot = document.getElementById("shadowslot");
        if (slot) slot.innerHTML = "";
        if (typeof window.toast === "function") window.toast(wasSharp ? "Verifieringen är uppdaterad!" : "Skarp styrning är nu på!");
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
        // Grön bakgrundsverifiering: posterna med sina faktiska värden
        // står i kortet och skarpt-trycket bekräftar dem — ett tryck.
        if (d.active && d.background && d.background.state === "green")
          state.items.forEach(function (i) { state.answers[i.id] = "yes"; });
        overlay().hidden = false;
        overlay().scrollTop = 0;
        if (d.probe && d.probe.state === "running") {
          state.probing = true;
          render();
          pollProbe();
        }
        else if (!d.active && d.verified && d.receipt) renderReceipt(d.receipt, state.items);
        else render();
      })
      .catch(function (e) {
        if (typeof window.toast === "function") window.toast(e.message);
      });
  }

  // Okänd status (t.ex. mitt i en omstart/uppdatering) försöks igen om
  // 5 s i stället för att fastna på "?" till nästa 30 s-varv - och ett
  // lyckat svar nollställer räknaren. Tak så en död server inte hamras;
  // 30 s-intervallet i init fortsätter efter taket.
  var retryTimers = {}, retryCounts = {};
  function scheduleRetry(key, fn) {
    if (retryTimers[key] || (retryCounts[key] || 0) >= 12) return;
    retryCounts[key] = (retryCounts[key] || 0) + 1;
    retryTimers[key] = setTimeout(function () { retryTimers[key] = null; fn(); }, 5000);
  }
  function retryOk(key) { retryCounts[key] = 0; }

  // EN brytare (Emil 2026-12-27): "Aktiv styrning" bara när huset styrs
  // skarpt OCH molnplaneringen är aktiv; annars "Skuggläge" (även moln
  // av/inaktiv/betalning pausad). Ingen separat Moln-pill längre.
  function refreshButton() {
    var btn = document.getElementById("sharpbtn");
    if (!btn) return;
    var get = function (u) {
      return fetch(u, { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .catch(function () { return null; });
    };
    Promise.all([get("api/verification"), get("api/planner/status")])
      .then(function (res) {
        var d = res[0], cloud = res[1];
        if (!d || !cloud) { unknownButton(btn, "⚡ " + tr("Aktiv styrning") + " ?",
          tr("Skarp styrning kunde inte läsas - läget är okänt. Tryck för att försöka igen."));
          scheduleRetry("sharp", refreshButton); return; }
        retryOk("sharp");
        btn.hidden = false;
        var aktiv = !d.active && !d.no_equipment && !!cloud.active;
        btn.classList.toggle("shadow", !aktiv);
        // Mobil toppbar: kort etikett på smal skärm så sidtiteln syns hel;
        // full text på dator. aria-label bär alltid hela förklaringen.
        // Utan styrbar utrustning styrs ingenting: knappen får aldrig
        // säga att aktiv styrning är på (Hoevelaken 4115abf3, 2026-12-20).
        var full = d.no_equipment ? tr("Ingen utrustning än")
          : d.needs_reverification ? tr("Verifiera igen")
          : aktiv ? tr("Aktiv styrning på")
          : tr("Skuggläge");
        var short = d.no_equipment ? tr("Skuggläge")
          : d.needs_reverification ? tr("Verifiera")
          : aktiv ? tr("Aktiv styrning")
          : tr("Skuggläge");
        btn.innerHTML = (d.needs_reverification ? "⚠ " : aktiv ? "⚡ " : "🕶️ ")
          + '<span class="tb-full">' + full + '</span><span class="tb-short">' + short + "</span>";
        btn.classList.toggle("ready",
          !!(d.active && cloud.active && d.background && d.background.state === "green"));
        btn.title = d.no_equipment
          ? tr("Ingen utrustning att styra än — tryck för att se vad som saknas")
          : d.needs_reverification
          ? tr("Utrustningen har ändrats sedan verifieringen — tryck för att bekräfta igen")
          : aktiv
          ? tr("Aktiv styrning är på: huset styrs skarpt med molnplaneringen — tryck för att se verifieringen")
          : d.active && d.background && d.background.state === "green" && cloud.active
          ? tr("Verifieringen är grön — tryck för att starta skarp styrning. Provskrivning ingår i trycket.")
          : d.active
          ? tr("Skuggläge — tryck för att verifiera och starta skarp styrning")
          : tr("Skuggläge gäller tills du slår på aktiv styrning.");
        btn.setAttribute("aria-label", btn.title);
      });
  }

  function unknownButton(btn, label, title) {
    var shell = document.getElementById("shell");
    if (!shell || !shell.classList.contains("on")) return;
    btn.hidden = false;
    btn.classList.add("shadow");
    btn.textContent = label;
    btn.title = title;
    btn.setAttribute("aria-label", title);
  }

  function init() {
    var btn = document.getElementById("sharpbtn");
    if (btn) btn.onclick = open;
    refreshButton();
    // Skuggläget kan ändras från Inställningar: håll knappen aktuell utan att störa.
    setInterval(function () {
      var shell = document.getElementById("shell");
      if (shell && shell.classList.contains("on") && overlay().hidden) { refreshButton(); }
    }, 30000);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();

  window.openVerification = open;
  window.refreshSharpButton = refreshButton;
})();
