/* EnergyWizard chattwidget. Lägg på sajten, sätt EW_CHAT_API till nuc-backenden.
   Ingen API-nyckel i webbläsaren. Språk från <html lang>, 15 sajtspråk. */
(function () {
  var API = window.EW_CHAT_API || "https://murrehtpc.axfors.se/ew-bot/chat";
  var T = {
    sv:["Fråga oss","Skriv din fråga…","Skicka","Hej! Fråga om EnergyWizard, Home Assistant eller Homey. Supporten är skriftlig.","Något gick fel. Skriv till oss på Messenger i stället."],
    en:["Ask us","Type your question…","Send","Hi! Ask about EnergyWizard, Home Assistant or Homey. Support is written.","Something went wrong. Message us on Messenger instead."],
    fr:["Posez une question","Votre question…","Envoyer","Bonjour ! Posez vos questions sur EnergyWizard. Support écrit.","Une erreur est survenue. Écrivez-nous sur Messenger."],
    it:["Chiedici","La tua domanda…","Invia","Ciao! Chiedi di EnergyWizard. Supporto scritto.","Qualcosa è andato storto. Scrivici su Messenger."],
    he:["שאלו אותנו","השאלה שלך…","שלח","שלום! שאלו על EnergyWizard. התמיכה בכתב.","משהו השתבש. כתבו לנו במסנג'ר."],
    ja:["質問する","質問を入力…","送信","こんにちは！EnergyWizardについて質問してください。サポートは文字のみです。","エラーが発生しました。Messengerでご連絡ください。"],
    ro:["Întreabă-ne","Întrebarea ta…","Trimite","Salut! Întreabă despre EnergyWizard. Suport scris.","Ceva nu a mers. Scrie-ne pe Messenger."],
    "zh-tw":["問我們","輸入你的問題…","傳送","你好！詢問 EnergyWizard 相關問題。支援以文字為主。","發生錯誤，請改用 Messenger 聯絡我們。"],
    is:["Spurðu okkur","Spurningin þín…","Senda","Halló! Spurðu um EnergyWizard. Stuðningur er skriflegur.","Eitthvað fór úrskeiðis. Sendu okkur á Messenger."],
    id:["Tanya kami","Pertanyaanmu…","Kirim","Halo! Tanyakan tentang EnergyWizard. Dukungan tertulis.","Terjadi kesalahan. Hubungi kami di Messenger."],
    ar:["اسألنا","سؤالك…","إرسال","مرحبًا! اسأل عن EnergyWizard. الدعم كتابي.","حدث خطأ. راسلنا على Messenger."],
    vi:["Hỏi chúng tôi","Câu hỏi của bạn…","Gửi","Xin chào! Hỏi về EnergyWizard. Hỗ trợ bằng văn bản.","Đã xảy ra lỗi. Hãy nhắn qua Messenger."],
    de:["Frag uns","Deine Frage…","Senden","Hallo! Frag zu EnergyWizard. Support ist schriftlich.","Etwas ist schiefgelaufen. Schreib uns auf Messenger."],
    pt:["Pergunte","A sua pergunta…","Enviar","Olá! Pergunte sobre o EnergyWizard. Suporte escrito.","Algo correu mal. Escreva-nos no Messenger."],
    cs:["Zeptejte se","Váš dotaz…","Odeslat","Dobrý den! Zeptejte se na EnergyWizard. Podpora je písemná.","Něco se pokazilo. Napište nám na Messenger."]
  };
  T.zh = T["zh-tw"];
  var lang = (document.documentElement.lang || "en").toLowerCase();
  var t = T[lang] || T[lang.split("-")[0]] || T.en;
  var rtl = lang === "ar" || lang === "he";
  var sticky = document.querySelector(".a17sticky");
  var bottom = (sticky ? sticky.offsetHeight + 10 : 16);
  var css = "#ewchat{position:fixed;bottom:calc(" + bottom + "px + env(safe-area-inset-bottom,0px));display:flex;flex-direction:column;align-items:" + (rtl ? "flex-start" : "flex-end") + ";gap:8px;" + (rtl ? "left" : "right") + ":16px;z-index:9999;font-family:system-ui,sans-serif;font-size:15px}" +
    "#ewchat *{box-sizing:border-box}" +
    "#ewchat button.open{background:#0b2239;color:#fff;border:2px solid #5fb4f5;border-radius:999px;padding:10px 18px;min-height:44px;font-size:15px;cursor:pointer;box-shadow:0 4px 16px rgba(0,0,0,.35)}" +
    "#ewchat .box{display:none;width:min(92vw,380px);height:min(70dvh,520px);background:#0b2239;color:#fff;border:1px solid #5fb4f5;border-radius:16px;flex-direction:column;overflow:hidden;box-shadow:0 8px 32px rgba(0,0,0,.45)}" +
    "#ewchat .head{display:flex;align-items:center;justify-content:space-between;padding:4px 6px;padding-inline-start:14px;border-bottom:1px solid #5fb4f5;font-weight:600}" +
    "#ewchat .head button{background:none;border:0;color:#fff;font-size:22px;line-height:1;width:44px;height:44px;cursor:pointer;border-radius:10px}" +
    "#ewchat .msgs{flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:8px}" +
    "#ewchat .m{max-width:85%;padding:8px 12px;border-radius:12px;line-height:1.4;white-space:pre-wrap}" +
    "#ewchat .me{align-self:flex-end;background:#5fb4f5;color:#0b2239}" +
    "#ewchat .bot{align-self:flex-start;background:#14365a}" +
    "#ewchat form{display:flex;gap:8px;padding:10px;border-top:1px solid #5fb4f5}" +
    "#ewchat input{flex:1;min-width:0;min-height:44px;padding:10px;border-radius:10px;border:1px solid #5fb4f5;font-size:16px}" +
    "#ewchat form button{background:#5fb4f5;color:#0b2239;border:0;border-radius:10px;padding:10px 14px;min-height:44px;font-weight:600;cursor:pointer}" +
    "@media (max-width:640px){" +
    "#ewchat{" + (rtl ? "left" : "right") + ":12px;font-size:14px}" +
    "#ewchat button.open{padding:8px 14px;font-size:14px;border-width:1.5px}" +
    "#ewchat .box{width:min(86vw,340px);height:min(58dvh,460px);border-radius:14px}" +
    "#ewchat .head{padding:2px 4px;padding-inline-start:12px}" +
    "#ewchat .msgs{padding:10px;gap:6px}" +
    "#ewchat .m{padding:7px 10px;line-height:1.35}" +
    "#ewchat form{gap:6px;padding:8px}" +
    "#ewchat input{padding:8px 10px}" +
    "#ewchat form button{padding:8px 12px;font-size:14px}" +
    "}";
  var style = document.createElement("style"); style.textContent = css; document.head.appendChild(style);
  var root = document.createElement("div"); root.id = "ewchat"; if (rtl) root.dir = "rtl";
  root.innerHTML = '<div class="box"><div class="head"><span>' + t[0] +
    '</span><button type="button" class="close" aria-label="×">×</button></div><div class="msgs"></div><form><input maxlength="1000" placeholder="' +
    t[1] + '"><button type="submit">' + t[2] + '</button></form></div><button class="open">' + t[0] + "</button>";
  document.body.appendChild(root);
  var box = root.querySelector(".box"), msgs = root.querySelector(".msgs"),
      form = root.querySelector("form"), input = root.querySelector("input"), history = [];
  function add(text, cls) { var d = document.createElement("div"); d.className = "m " + cls; d.textContent = text; msgs.appendChild(d); msgs.scrollTop = msgs.scrollHeight; }
  var openBtn = root.querySelector(".open");
  /* Tangentbord på mobil: visualViewport krymper medan layout-viewporten står
     kvar, så panelen (fixed mot botten) hamnar bakom tangentbordet och man ser
     inte vad man skriver. Lyft panelen över tangentbordet och krymp den till
     synlig höjd; återställ när tangentbordet stängs. */
  var vv = window.visualViewport;
  function fitViewport() {
    if (!vv) return;
    var kb = window.innerHeight - vv.height - vv.offsetTop;
    if (kb > 80) {
      root.style.bottom = Math.round(kb + 8) + "px";
      var normal = window.innerWidth <= 640 ?
        Math.min(window.innerHeight * 0.58, 460) : Math.min(window.innerHeight * 0.7, 520);
      box.style.height = Math.max(160, Math.min(normal, vv.height - 16)) + "px";
    } else {
      root.style.bottom = ""; box.style.height = "";
    }
    msgs.scrollTop = msgs.scrollHeight;
  }
  if (vv) { vv.addEventListener("resize", fitViewport); vv.addEventListener("scroll", fitViewport); }
  window.addEventListener("resize", fitViewport);
  input.addEventListener("focus", function () { setTimeout(fitViewport, 60); setTimeout(fitViewport, 320); });
  input.addEventListener("blur", function () { setTimeout(fitViewport, 60); });
  /* Bakåtknapp/gest på telefonen ska stänga chatten, inte lämna sidan:
     öppning pushar ett history-state, popstate stänger panelen. Stängning
     med krysset går bakåt i historiken så inget extra state blir kvar. */
  var pushed = false;
  function toggle(show, fromPop) {
    box.style.display = show ? "flex" : "none";
    openBtn.style.display = show ? "none" : "";
    if (show) {
      if (!msgs.children.length) add(t[3], "bot");
      if (!pushed) { try { window.history.pushState({ ewchat: 1 }, ""); pushed = true; } catch (e) {} }
      input.focus();
    } else if (pushed) {
      pushed = false;
      if (!fromPop) window.history.back();
    }
    fitViewport();
  }
  window.addEventListener("popstate", function () {
    if (box.style.display === "flex") toggle(false, true);
  });
  openBtn.onclick = function () { toggle(true); };
  root.querySelector(".close").onclick = function () { toggle(false); };
  form.onsubmit = function (e) {
    e.preventDefault(); var q = input.value.trim(); if (!q) return;
    input.value = ""; add(q, "me");
    fetch(API, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: q, history: history }) })
      .then(function (r) { return r.json(); })
      .then(function (d) { var a = d.reply || t[4]; add(a, "bot");
        history.push({ role: "user", text: q }, { role: "assistant", text: a }); history = history.slice(-6); })
      .catch(function () { add(t[4], "bot"); });
  };
})();
