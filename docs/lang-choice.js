/* Automatiskt sprakval (Emil 2026-12-23).
   Roten (svenska startsidan) laddar filen synkront i head med data-auto:
   sparat manuellt val vinner alltid, annars matchas navigator.languages
   mot sajtens 15 sprak. Ingen match = stanna pa svenska (nuvarande
   standard; engelska vore ett tyst byte av standard for alla).
   Alla sidor laddar filen for att spara manuellt val fran sprakmenyn.
   Direktlankar till /en/ osv redirectas aldrig: auto kor bara pa roten. */
(function () {
  'use strict';
  var LANGS = ['sv', 'en', 'fr', 'it', 'he', 'ja', 'ro', 'zh', 'is', 'id',
               'ar', 'vi', 'de', 'pt', 'cs'];
  var KEY = 'ew-lang';

  function matchLanguage(languages) {
    for (var i = 0; i < (languages || []).length; i++) {
      var tag = String(languages[i] || '').toLowerCase();
      var primary = tag.split('-')[0];
      if (primary === 'iw') primary = 'he';   // aldre kod for hebreiska
      if (primary === 'in') primary = 'id';   // aldre kod for indonesiska
      // zh: sajten har bara traditionell kinesiska (zh), sa all kinesiska
      // gar dit i stallet for att falla tillbaka pa svenska.
      if (LANGS.indexOf(primary) !== -1) return primary;
    }
    return null;
  }

  // Returnerar sprakkoden att redirecta till fran roten, eller null = stanna.
  function pickRedirect(saved, languages) {
    if (saved && LANGS.indexOf(saved) !== -1) {
      return saved === 'sv' ? null : saved;  // manuellt val vinner alltid
    }
    var match = matchLanguage(languages);
    return match && match !== 'sv' ? match : null;
  }

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = { LANGS: LANGS, matchLanguage: matchLanguage,
                       pickRedirect: pickRedirect };
    return;
  }

  var script = document.currentScript;
  if (script && script.dataset && script.dataset.auto) {
    var saved = null;
    try { saved = window.localStorage.getItem(KEY); } catch (e) { /* privat lage */ }
    var target = pickRedirect(saved, navigator.languages ||
                              [navigator.language]);
    if (target) {
      window.location.replace(target + '/' + window.location.search +
                              window.location.hash);
      return;
    }
  }

  // Spara manuellt val: klick i sprakmenyn (startsidor .lang, Homey .langs a).
  document.addEventListener('DOMContentLoaded', function () {
    var links = document.querySelectorAll('a.lang, .langs a');
    for (var i = 0; i < links.length; i++) {
      links[i].addEventListener('click', function () {
        var parts = new URL(this.href, window.location.href)
          .pathname.split('/').filter(Boolean);
        var lang = 'sv';
        for (var j = 0; j < parts.length; j++) {
          if (LANGS.indexOf(parts[j]) !== -1 && parts[j] !== 'sv') {
            lang = parts[j];
          }
        }
        try { window.localStorage.setItem(KEY, lang); } catch (e) { /* ignore */ }
      });
    }
  });
})();
