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
  var bottom = document.querySelector(".a17sticky") ? 84 : 16;
  var css = "#ewchat{position:fixed;bottom:" + bottom + "px;display:flex;flex-direction:column;align-items:" + (rtl ? "flex-start" : "flex-end") + ";gap:8px;" + (rtl ? "left" : "right") + ":16px;z-index:9999;font-family:system-ui,sans-serif}" +
    "#ewchat button.open{background:#0b2239;color:#fff;border:2px solid #5fb4f5;border-radius:999px;padding:12px 20px;font-size:16px;cursor:pointer}" +
    "#ewchat .box{display:none;width:min(92vw,380px);height:min(70vh,520px);background:#0b2239;color:#fff;border:1px solid #5fb4f5;border-radius:16px;flex-direction:column;overflow:hidden}" +
    "#ewchat .msgs{flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:8px}" +
    "#ewchat .m{max-width:85%;padding:8px 12px;border-radius:12px;line-height:1.4;white-space:pre-wrap}" +
    "#ewchat .me{align-self:flex-end;background:#5fb4f5;color:#0b2239}" +
    "#ewchat .bot{align-self:flex-start;background:#14365a}" +
    "#ewchat form{display:flex;gap:8px;padding:10px;border-top:1px solid #5fb4f5}" +
    "#ewchat input{flex:1;padding:10px;border-radius:10px;border:1px solid #5fb4f5;font-size:16px}" +
    "#ewchat form button{background:#5fb4f5;color:#0b2239;border:0;border-radius:10px;padding:10px 14px;font-weight:600}";
  var style = document.createElement("style"); style.textContent = css; document.head.appendChild(style);
  var root = document.createElement("div"); root.id = "ewchat"; if (rtl) root.dir = "rtl";
  root.innerHTML = '<div class="box"><div class="msgs"></div><form><input maxlength="1000" placeholder="' +
    t[1] + '"><button type="submit">' + t[2] + '</button></form></div><button class="open">' + t[0] + "</button>";
  document.body.appendChild(root);
  var box = root.querySelector(".box"), msgs = root.querySelector(".msgs"),
      form = root.querySelector("form"), input = root.querySelector("input"), history = [];
  function add(text, cls) { var d = document.createElement("div"); d.className = "m " + cls; d.textContent = text; msgs.appendChild(d); msgs.scrollTop = msgs.scrollHeight; }
  root.querySelector(".open").onclick = function () {
    var show = box.style.display !== "flex"; box.style.display = show ? "flex" : "none";
    if (show && !msgs.children.length) add(t[3], "bot"); if (show) input.focus();
  };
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
