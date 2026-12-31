// Drivrutinskatalog med ärlig status (Emil 2026-12-31, steg 4 av 6).
// Renderar #eqgrid ur data/driver-catalog.json, som genereras ur
// registren (smartbox/brand_control.py + FTW-drivrutinerna +
// simulatorbevisen) av scripts/generate_driver_catalog.py och låses
// färsk av test. Inga handskrivna märkeslistor på sajten längre:
// det som står här är det koden faktiskt innehåller, med bevisnivå
// per rad — riktig hårdvara, FTW:s egen verifiering, simulator,
// skuggläge eller bara läsning. Aldrig överdrivet.
(function () {
  "use strict";
  var grid = document.getElementById("eqgrid");
  var search = document.getElementById("eqsearch");
  if (!grid || !search) return;
  var lang = (document.documentElement.lang || "sv").slice(0, 2);
  var T = {
    sv: { roles: { heatpump: "🌡️ Värmepump", battery: "🔋 Husbatteri", solar: "☀️ Solceller", meter: "⚡ Elmätare", car: "🚗 Elbil", charger: "🔌 Laddbox", spa: "🛁 Spabad", other: "💡 Övrigt" },
      control: "Styr", read: "Läser bara", missing: "Saknas", unknown: "Förmåga okänd",
      proof: { ew_hardware: "Provad skarp i riktigt hus", ftw_hardware: "FTW-verifierad på hårdvara (inte hos oss)", simulator: "Simulatorprovad — skuggläge först i riktigt hus", shadow: "Styrbar i skuggläge, ej hårdvaruprovad", unproven: "Obevisad — skuggläge först", read_only: "Läses, styrs inte", missing: "Ingen lokal väg ännu" },
      note: { own_fake: "egen fake-enhet i CI", ftw_simulator: "FTW-drivrutin mot Sourcefuls simulator", ocpp_server: "OCPP-servern simulatorprovad, märket ej hårdvaruprovat", simulator_gap: "känd avvikelse mot simulatorn — bevisar inget ännu" },
      models: "Testade modeller", driver: "Drivrutin", ftw: "FTW-drivrutin (lokal)", brand: "Via Home Assistant / lokalt API",
      hits: "träffar", nohits: "Ingen träff. Märket kan ändå läsas via generiska Home Assistant-entiteter — sök i mitt hem hittar det åt dig.",
      loading: "Laddar katalogen…", failed: "Katalogen kunde inte laddas. Se märkeslistan på GitHub." },
    en: { roles: { heatpump: "🌡️ Heat pump", battery: "🔋 Home battery", solar: "☀️ Solar", meter: "⚡ Energy meter", car: "🚗 EV", charger: "🔌 EV charger", spa: "🛁 Hot tub", other: "💡 Other" },
      control: "Controls", read: "Reads only", missing: "Missing", unknown: "Capability unknown",
      proof: { ew_hardware: "Proven live in a real home", ftw_hardware: "FTW-verified on hardware (not by us)", simulator: "Simulator-tested — shadow mode first in a real home", shadow: "Controllable in shadow mode, not hardware-proven", unproven: "Unproven — shadow mode first", read_only: "Read, not controlled", missing: "No local path yet" },
      note: { own_fake: "own fake device in CI", ftw_simulator: "FTW driver against Sourceful's simulator", ocpp_server: "OCPP server simulator-tested, brand not hardware-proven", simulator_gap: "known deviation against the simulator — proves nothing yet" },
      models: "Tested models", driver: "Driver", ftw: "FTW driver (local)", brand: "Via Home Assistant / local API",
      hits: "matches", nohits: "No match. The brand may still be read via generic Home Assistant entities — Search my home finds it for you.",
      loading: "Loading the catalogue…", failed: "The catalogue could not be loaded. See the brand list on GitHub." },
    de: { roles: { heatpump: "🌡️ Wärmepumpe", battery: "🔋 Hausbatterie", solar: "☀️ Solar", meter: "⚡ Stromzähler", car: "🚗 Elektroauto", charger: "🔌 Wallbox", spa: "🛁 Whirlpool", other: "💡 Sonstiges" },
      control: "Steuert", read: "Liest nur", missing: "Fehlt", unknown: "Fähigkeit unbekannt",
      proof: { ew_hardware: "In echtem Haus scharf bewiesen", ftw_hardware: "FTW-verifiziert an Hardware (nicht bei uns)", simulator: "Simulatorgetestet — zuerst Schattenmodus im echten Haus", shadow: "Im Schattenmodus steuerbar, nicht hardwarebewiesen", unproven: "Unbewiesen — zuerst Schattenmodus", read_only: "Wird gelesen, nicht gesteuert", missing: "Noch kein lokaler Weg" },
      note: { own_fake: "eigenes Fake-Gerät in CI", ftw_simulator: "FTW-Treiber gegen Sourcefuls Simulator", ocpp_server: "OCPP-Server simulatorgetestet, Marke nicht hardwarebewiesen", simulator_gap: "bekannte Abweichung gegen den Simulator — beweist noch nichts" },
      models: "Getestete Modelle", driver: "Treiber", ftw: "FTW-Treiber (lokal)", brand: "Über Home Assistant / lokale API",
      hits: "Treffer", nohits: "Kein Treffer. Die Marke kann trotzdem über generische Home-Assistant-Entitäten gelesen werden — Suche in meinem Zuhause findet sie.",
      loading: "Katalog wird geladen…", failed: "Katalog konnte nicht geladen werden. Siehe Markenliste auf GitHub." },
    fr: { roles: { heatpump: "🌡️ Pompe à chaleur", battery: "🔋 Batterie domestique", solar: "☀️ Solaire", meter: "⚡ Compteur", car: "🚗 Voiture électrique", charger: "🔌 Borne de recharge", spa: "🛁 Spa", other: "💡 Autre" },
      control: "Pilote", read: "Lit seulement", missing: "Absent", unknown: "Capacité inconnue",
      proof: { ew_hardware: "Prouvé en réel dans une vraie maison", ftw_hardware: "Vérifié par FTW sur matériel (pas chez nous)", simulator: "Testé en simulateur — mode ombre d'abord en maison réelle", shadow: "Pilotable en mode ombre, non prouvé sur matériel", unproven: "Non prouvé — mode ombre d'abord", read_only: "Lu, non piloté", missing: "Pas encore de voie locale" },
      note: { own_fake: "faux appareil propre en CI", ftw_simulator: "pilote FTW contre le simulateur de Sourceful", ocpp_server: "serveur OCPP testé en simulateur, marque non prouvée sur matériel", simulator_gap: "écart connu contre le simulateur — ne prouve rien encore" },
      models: "Modèles testés", driver: "Pilote", ftw: "Pilote FTW (local)", brand: "Via Home Assistant / API locale",
      hits: "résultats", nohits: "Aucun résultat. La marque peut quand même être lue via des entités Home Assistant génériques — Rechercher dans ma maison la trouve.",
      loading: "Chargement du catalogue…", failed: "Le catalogue n'a pas pu être chargé. Voir la liste des marques sur GitHub." },
    it: { roles: { heatpump: "🌡️ Pompa di calore", battery: "🔋 Batteria domestica", solar: "☀️ Solare", meter: "⚡ Contatore", car: "🚗 Auto elettrica", charger: "🔌 Colonnina", spa: "🛁 Idromassaggio", other: "💡 Altro" },
      control: "Controlla", read: "Solo lettura", missing: "Mancante", unknown: "Capacità sconosciuta",
      proof: { ew_hardware: "Provato dal vivo in una casa vera", ftw_hardware: "Verificato da FTW su hardware (non da noi)", simulator: "Testato in simulatore — prima modalità ombra in casa vera", shadow: "Controllabile in modalità ombra, non provato su hardware", unproven: "Non provato — prima modalità ombra", read_only: "Letto, non controllato", missing: "Nessun percorso locale ancora" },
      note: { own_fake: "dispositivo finto proprio in CI", ftw_simulator: "driver FTW contro il simulatore di Sourceful", ocpp_server: "server OCPP testato in simulatore, marca non provata su hardware", simulator_gap: "deviazione nota contro il simulatore — non prova ancora nulla" },
      models: "Modelli testati", driver: "Driver", ftw: "Driver FTW (locale)", brand: "Tramite Home Assistant / API locale",
      hits: "risultati", nohits: "Nessun risultato. La marca può comunque essere letta tramite entità Home Assistant generiche — Cerca in casa mia la trova.",
      loading: "Caricamento del catalogo…", failed: "Catalogo non caricato. Vedi l'elenco marche su GitHub." },
    pt: { roles: { heatpump: "🌡️ Bomba de calor", battery: "🔋 Bateria doméstica", solar: "☀️ Solar", meter: "⚡ Medidor", car: "🚗 Carro elétrico", charger: "🔌 Carregador", spa: "🛁 Spa", other: "💡 Outro" },
      control: "Controla", read: "Só lê", missing: "Em falta", unknown: "Capacidade desconhecida",
      proof: { ew_hardware: "Provado ao vivo numa casa real", ftw_hardware: "Verificado pela FTW em hardware (não por nós)", simulator: "Testado em simulador — modo sombra primeiro em casa real", shadow: "Controlável em modo sombra, não provado em hardware", unproven: "Não provado — modo sombra primeiro", read_only: "Lido, não controlado", missing: "Ainda sem via local" },
      note: { own_fake: "dispositivo falso próprio em CI", ftw_simulator: "driver FTW contra o simulador da Sourceful", ocpp_server: "servidor OCPP testado em simulador, marca não provada em hardware", simulator_gap: "desvio conhecido contra o simulador — ainda não prova nada" },
      models: "Modelos testados", driver: "Driver", ftw: "Driver FTW (local)", brand: "Via Home Assistant / API local",
      hits: "resultados", nohits: "Sem resultados. A marca pode mesmo assim ser lida via entidades genéricas do Home Assistant — Pesquisar na minha casa encontra-a.",
      loading: "A carregar o catálogo…", failed: "O catálogo não carregou. Veja a lista de marcas no GitHub." },
    cs: { roles: { heatpump: "🌡️ Tepelné čerpadlo", battery: "🔋 Domácí baterie", solar: "☀️ Solár", meter: "⚡ Elektroměr", car: "🚗 Elektromobil", charger: "🔌 Nabíječka", spa: "🛁 Vířivka", other: "💡 Ostatní" },
      control: "Řídí", read: "Jen čte", missing: "Chybí", unknown: "Schopnost neznámá",
      proof: { ew_hardware: "Ověřeno naostro ve skutečném domě", ftw_hardware: "FTW ověřeno na hardwaru (ne u nás)", simulator: "Testováno v simulátoru — ve skutečném domě nejdřív stínový režim", shadow: "Řiditelné ve stínovém režimu, neověřeno na hardwaru", unproven: "Neověřeno — nejdřív stínový režim", read_only: "Čte se, neřídí", missing: "Zatím žádná lokální cesta" },
      note: { own_fake: "vlastní falešné zařízení v CI", ftw_simulator: "FTW ovladač proti simulátoru Sourceful", ocpp_server: "OCPP server testován v simulátoru, značka neověřena na hardwaru", simulator_gap: "známá odchylka vůči simulátoru — zatím nic nedokazuje" },
      models: "Testované modely", driver: "Ovladač", ftw: "FTW ovladač (lokální)", brand: "Přes Home Assistant / lokální API",
      hits: "výsledků", nohits: "Žádný výsledek. Značku lze přesto číst přes generické entity Home Assistant — Hledat v mém domě ji najde.",
      loading: "Načítám katalog…", failed: "Katalog se nepodařilo načíst. Viz seznam značek na GitHubu." },
    ro: { roles: { heatpump: "🌡️ Pompă de căldură", battery: "🔋 Baterie casnică", solar: "☀️ Solar", meter: "⚡ Contor", car: "🚗 Mașină electrică", charger: "🔌 Încărcător", spa: "🛁 Jacuzzi", other: "💡 Altele" },
      control: "Controlează", read: "Doar citește", missing: "Lipsește", unknown: "Capacitate necunoscută",
      proof: { ew_hardware: "Dovedit live într-o casă reală", ftw_hardware: "Verificat de FTW pe hardware (nu la noi)", simulator: "Testat în simulator — mai întâi mod umbră în casă reală", shadow: "Controlabil în mod umbră, nedovedit pe hardware", unproven: "Nedovedit — mai întâi mod umbră", read_only: "Citit, necontrolat", missing: "Încă fără cale locală" },
      note: { own_fake: "dispozitiv fals propriu în CI", ftw_simulator: "driver FTW contra simulatorului Sourceful", ocpp_server: "server OCPP testat în simulator, marcă nedovedită pe hardware", simulator_gap: "abatere cunoscută față de simulator — nu dovedește încă nimic" },
      models: "Modele testate", driver: "Driver", ftw: "Driver FTW (local)", brand: "Prin Home Assistant / API local",
      hits: "rezultate", nohits: "Niciun rezultat. Marca poate fi totuși citită prin entități generice Home Assistant — Caută în casa mea o găsește.",
      loading: "Se încarcă catalogul…", failed: "Catalogul nu s-a încărcat. Vezi lista de mărci pe GitHub." },
    is: { roles: { heatpump: "🌡️ Varmadæla", battery: "🔋 Heimilisrafhlaða", solar: "☀️ Sólar", meter: "⚡ Rafmagnsmælir", car: "🚗 Rafbíll", charger: "🔌 Hleðslustöð", spa: "🛁 Pottur", other: "💡 Annað" },
      control: "Stýrir", read: "Les aðeins", missing: "Vantar", unknown: "Geta óþekkt",
      proof: { ew_hardware: "Sannað í alvöru í raunverulegu húsi", ftw_hardware: "FTW-staðfest á vélbúnaði (ekki hjá okkur)", simulator: "Prófað í hermi — skuggahamur fyrst í raunverulegu húsi", shadow: "Stýranlegt í skuggaham, ekki sannað á vélbúnaði", unproven: "Ósannað — skuggahamur fyrst", read_only: "Lesist, ekki stýrt", missing: "Engin staðbundin leið enn" },
      note: { own_fake: "eigið fölskt tæki í CI", ftw_simulator: "FTW-rekill gegn hermi Sourceful", ocpp_server: "OCPP-þjónn prófaður í hermi, merki ekki sannað á vélbúnaði", simulator_gap: "þekkt frávik gagnvart hermi — sannar ekkert enn" },
      models: "Prófuð módel", driver: "Rekill", ftw: "FTW-rekill (staðbundinn)", brand: "Um Home Assistant / staðbundið API",
      hits: "niðurstöður", nohits: "Engin niðurstaða. Merkið má samt lesa um almennar Home Assistant-einingar — Leita í húsinu mínu finnur það.",
      loading: "Hleð skrána…", failed: "Skráin hlóðst ekki. Sjá merkjalistann á GitHub." },
    ar: { roles: { heatpump: "🌡️ مضخة حرارة", battery: "🔋 بطارية منزلية", solar: "☀️ طاقة شمسية", meter: "⚡ عداد كهرباء", car: "🚗 سيارة كهربائية", charger: "🔌 شاحن", spa: "🛁 جاكوزي", other: "💡 أخرى" },
      control: "يتحكم", read: "يقرأ فقط", missing: "غير موجود", unknown: "قدرة غير معروفة",
      proof: { ew_hardware: "مُثبت فعليًا في منزل حقيقي", ftw_hardware: "تحققت منه FTW على عتاد (ليس لدينا)", simulator: "مُختبَر في محاكي — وضع الظل أولًا في منزل حقيقي", shadow: "قابل للتحكم في وضع الظل، غير مُثبت على عتاد", unproven: "غير مُثبت — وضع الظل أولًا", read_only: "يُقرأ ولا يُتحكم فيه", missing: "لا مسار محلي بعد" },
      note: { own_fake: "جهاز وهمي خاص في CI", ftw_simulator: "مشغل FTW ضد محاكي Sourceful", ocpp_server: "خادم OCPP مُختبَر في محاكي، العلامة غير مُثبتة على عتاد", simulator_gap: "انحراف معروف ضد المحاكي — لا يثبت شيئًا بعد" },
      models: "الموديلات المُختبَرة", driver: "المشغل", ftw: "مشغل FTW (محلي)", brand: "عبر Home Assistant / واجهة محلية",
      hits: "نتيجة", nohits: "لا نتائج. قد تُقرأ العلامة رغم ذلك عبر كيانات Home Assistant العامة — البحث في منزلي يجده.",
      loading: "جارٍ تحميل الكتالوج…", failed: "تعذر تحميل الكتالوج. انظر قائمة العلامات على GitHub." },
    he: { roles: { heatpump: "🌡️ משאבת חום", battery: "🔋 סוללה ביתית", solar: "☀️ סולארי", meter: "⚡ מונה חשמל", car: "🚗 רכב חשמלי", charger: "🔌 מטען", spa: "🛁 ג'קוזי", other: "💡 אחר" },
      control: "שולט", read: "קורא בלבד", missing: "חסר", unknown: "יכולת לא ידועה",
      proof: { ew_hardware: "הוכח חי בבית אמיתי", ftw_hardware: "אומת על ידי FTW על חומרה (לא אצלנו)", simulator: "נבדק בסימולטור — מצב צל קודם בבית אמיתי", shadow: "ניתן לשליטה במצב צל, לא הוכח על חומרה", unproven: "לא הוכח — מצב צל קודם", read_only: "נקרא, לא נשלט", missing: "אין עדיין נתיב מקומי" },
      note: { own_fake: "מכשיר דמה משלנו ב-CI", ftw_simulator: "דרייבר FTW מול הסימולטור של Sourceful", ocpp_server: "שרת OCPP נבדק בסימולטור, המותג לא הוכח על חומרה", simulator_gap: "סטייה ידועה מול הסימולטור — עדיין לא מוכיח דבר" },
      models: "דגמים שנבדקו", driver: "דרייבר", ftw: "דרייבר FTW (מקומי)", brand: "דרך Home Assistant / API מקומי",
      hits: "תוצאות", nohits: "אין תוצאה. המותג עדיין יכול להיקרא דרך ישויות Home Assistant גנריות — חיפוש בבית שלי מוצא אותו.",
      loading: "טוען את הקטלוג…", failed: "הקטלוג לא נטען. ראו את רשימת המותגים ב-GitHub." },
    id: { roles: { heatpump: "🌡️ Pompa panas", battery: "🔋 Baterai rumah", solar: "☀️ Surya", meter: "⚡ Meteran listrik", car: "🚗 Mobil listrik", charger: "🔌 Pengisi daya", spa: "🛁 Spa", other: "💡 Lainnya" },
      control: "Mengontrol", read: "Hanya membaca", missing: "Tidak ada", unknown: "Kemampuan tidak diketahui",
      proof: { ew_hardware: "Terbukti langsung di rumah nyata", ftw_hardware: "Diverifikasi FTW di perangkat keras (bukan di kami)", simulator: "Diuji di simulator — mode bayangan dulu di rumah nyata", shadow: "Dapat dikontrol dalam mode bayangan, belum terbukti di perangkat keras", unproven: "Belum terbukti — mode bayangan dulu", read_only: "Dibaca, tidak dikontrol", missing: "Belum ada jalur lokal" },
      note: { own_fake: "perangkat palsu sendiri di CI", ftw_simulator: "driver FTW melawan simulator Sourceful", ocpp_server: "server OCPP diuji di simulator, merek belum terbukti di perangkat keras", simulator_gap: "penyimpangan dikenal terhadap simulator — belum membuktikan apa pun" },
      models: "Model yang diuji", driver: "Driver", ftw: "Driver FTW (lokal)", brand: "Via Home Assistant / API lokal",
      hits: "hasil", nohits: "Tidak ada hasil. Merek mungkin tetap terbaca via entitas Home Assistant generik — Cari di rumah saya menemukannya.",
      loading: "Memuat katalog…", failed: "Katalog gagal dimuat. Lihat daftar merek di GitHub." },
    vi: { roles: { heatpump: "🌡️ Bơm nhiệt", battery: "🔋 Pin nhà", solar: "☀️ Điện mặt trời", meter: "⚡ Đồng hồ điện", car: "🚗 Xe điện", charger: "🔌 Bộ sạc", spa: "🛁 Bồn sục", other: "💡 Khác" },
      control: "Điều khiển", read: "Chỉ đọc", missing: "Thiếu", unknown: "Khả năng chưa rõ",
      proof: { ew_hardware: "Đã chứng minh trực tiếp trong nhà thật", ftw_hardware: "FTW xác minh trên phần cứng (không phải ở chúng tôi)", simulator: "Đã thử trong mô phỏng — chế độ bóng trước trong nhà thật", shadow: "Điều khiển được ở chế độ bóng, chưa chứng minh trên phần cứng", unproven: "Chưa chứng minh — chế độ bóng trước", read_only: "Đọc, không điều khiển", missing: "Chưa có đường cục bộ" },
      note: { own_fake: "thiết bị giả riêng trong CI", ftw_simulator: "driver FTW chống mô phỏng của Sourceful", ocpp_server: "máy chủ OCPP thử trong mô phỏng, hãng chưa chứng minh trên phần cứng", simulator_gap: "sai lệch đã biết so với mô phỏng — chưa chứng minh gì" },
      models: "Mẫu đã thử", driver: "Driver", ftw: "Driver FTW (cục bộ)", brand: "Qua Home Assistant / API cục bộ",
      hits: "kết quả", nohits: "Không có kết quả. Hãng vẫn có thể đọc qua thực thể Home Assistant chung — Tìm trong nhà tôi sẽ thấy.",
      loading: "Đang tải danh mục…", failed: "Không tải được danh mục. Xem danh sách hãng trên GitHub." },
    ja: { roles: { heatpump: "🌡️ ヒートポンプ", battery: "🔋 家庭用バッテリー", solar: "☀️ 太陽光", meter: "⚡ 電力量計", car: "🚗 EV", charger: "🔌 充電器", spa: "🛁 スパ", other: "💡 その他" },
      control: "制御", read: "読み取りのみ", missing: "なし", unknown: "能力不明",
      proof: { ew_hardware: "実際の家で実証済み", ftw_hardware: "FTWがハードウェアで検証（当方ではありません）", simulator: "シミュレーターでテスト済み — 実家ではまずシャドウモード", shadow: "シャドウモードで制御可能、ハードウェア未実証", unproven: "未実証 — まずシャドウモード", read_only: "読み取り、制御なし", missing: "ローカル経路はまだなし" },
      note: { own_fake: "CIの自作フェイク機器", ftw_simulator: "Sourcefulのシミュレーターに対するFTWドライバー", ocpp_server: "OCPPサーバーはシミュレーターでテスト済み、ブランドはハードウェア未実証", simulator_gap: "シミュレーターとの既知の差異 — まだ何も証明しません" },
      models: "テスト済みモデル", driver: "ドライバー", ftw: "FTWドライバー（ローカル）", brand: "Home Assistant / ローカルAPI経由",
      hits: "件", nohits: "結果なし。汎用Home Assistantエンティティ経由で読める場合があります — 家の中を検索で見つかります。",
      loading: "カタログを読み込み中…", failed: "カタログを読み込めませんでした。GitHubのブランド一覧をご覧ください。" },
    zh: { roles: { heatpump: "🌡️ 熱泵", battery: "🔋 家用電池", solar: "☀️ 太陽能", meter: "⚡ 電錶", car: "🚗 電動車", charger: "🔌 充電樁", spa: "🛁 水療池", other: "💡 其他" },
      control: "控制", read: "僅讀取", missing: "缺失", unknown: "能力未知",
      proof: { ew_hardware: "已在真實住宅實證", ftw_hardware: "FTW 在硬體上驗證（不是我們）", simulator: "模擬器測試過 — 真實住宅先影子模式", shadow: "影子模式可控制，未在硬體實證", unproven: "未實證 — 先影子模式", read_only: "讀取，不控制", missing: "尚無本地路徑" },
      note: { own_fake: "CI 中的自製假裝置", ftw_simulator: "FTW 驅動對 Sourceful 模擬器", ocpp_server: "OCPP 伺服器模擬器測試過，品牌未在硬體實證", simulator_gap: "與模擬器的已知偏差 — 尚未證明任何事" },
      models: "測試過的型號", driver: "驅動", ftw: "FTW 驅動（本地）", brand: "經 Home Assistant / 本地 API",
      hits: "個結果", nohits: "無結果。該品牌仍可能經通用 Home Assistant 實體讀取 — 在我家搜尋可找到。",
      loading: "載入目錄中…", failed: "目錄載入失敗。請看 GitHub 品牌清單。" }
  };
  var t = T[lang] || T.en;
  var esc = function (s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); };
  var DOT = { ew_hardware: "live", ftw_hardware: "ctrl", simulator: "ctrl", shadow: "read", unproven: "read", read_only: "read", missing: "read" };
  var entries = [], activeCat = "all";

  var legend = document.querySelector(".eq-legend");
  if (legend) {
    legend.innerHTML = ["ew_hardware", "ftw_hardware", "simulator", "shadow", "read_only"].map(function (p) {
      return '<span class="eq-legend-item"><i class="eq-dot ' + DOT[p] + '"></i> <b>' + esc(t.proof[p]) + "</b></span>";
    }).join("");
  }

  function norm(s) {
    return String(s || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase();
  }
  function render() {
    var words = norm(search.value).split(/\s+/).filter(Boolean);
    var hits = entries.filter(function (e) {
      if (activeCat !== "all" && e.roles.indexOf(activeCat) < 0) return false;
      return words.every(function (w) { return e.search.indexOf(w) >= 0 || norm(e.name).indexOf(w) >= 0; });
    });
    var byRole = {};
    hits.forEach(function (e) {
      var role = activeCat !== "all" ? activeCat : e.role;
      (byRole[role] = byRole[role] || []).push(e);
    });
    var roles = Object.keys(t.roles).filter(function (r) { return byRole[r]; });
    if (!hits.length) {
      grid.innerHTML = '<div class="card eq-card wide"><p class="note">' + esc(t.nohits) + "</p></div>";
      return;
    }
    grid.innerHTML = roles.map(function (role) {
      var chips = byRole[role].map(function (e) {
        var ctrl = e.control === "control" ? t.control : e.control === "read" ? t.read : e.control === "missing" ? t.missing : t.unknown;
        var bits = [ctrl, t.proof[e.proof]];
        if (e.proof_note && t.note[e.proof_note]) bits.push(t.note[e.proof_note]);
        bits.push(e.source === "ftw" ? t.ftw : t.brand);
        if (e.driver) bits.push(t.driver + ": " + e.driver);
        if (e.models && e.models.length) bits.push(t.models + ": " + e.models.join(", "));
        if (e.note) bits.push(e.note);
        return '<span class="eq-chip ' + DOT[e.proof] + '" title="' + esc(bits.join(" · ")) + '">' +
          '<i class="eq-dot ' + DOT[e.proof] + '"></i>' + esc(e.brand && e.source === "ftw" && e.name !== e.brand ? e.name : (e.brand || e.name)) +
          " <small>" + esc(ctrl + " · " + t.proof[e.proof]) + "</small></span>";
      }).join("");
      return '<div class="card eq-card wide" data-cat="' + role + '"><div class="eq-card-head"><h3>' +
        esc(t.roles[role]) + '</h3><span class="eq-count">' + byRole[role].length + " " + esc(t.hits) +
        '</span></div><div class="eq-chips">' + chips + "</div></div>";
    }).join("");
  }

  grid.innerHTML = '<div class="card eq-card wide"><p class="note">' + esc(t.loading) + "</p></div>";
  var url = new URL("data/driver-catalog.json", document.currentScript.src);
  fetch(url, { cache: "no-store" }).then(function (r) {
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }).then(function (d) {
    entries = d.entries || [];
    render();
  }).catch(function () {
    grid.innerHTML = '<div class="card eq-card wide"><p class="note">' + esc(t.failed) + "</p></div>";
  });

  search.addEventListener("input", render);
  document.querySelectorAll(".eq-tab").forEach(function (btn) {
    btn.addEventListener("click", function () {
      activeCat = btn.dataset.cat || "all";
      document.querySelectorAll(".eq-tab").forEach(function (b) { b.classList.toggle("on", b === btn); });
      render();
    });
  });
  document.querySelectorAll(".works a.p[data-q]").forEach(function (a) {
    a.addEventListener("click", function () {
      search.value = a.dataset.q || "";
      activeCat = "all";
      document.querySelectorAll(".eq-tab").forEach(function (b) { b.classList.toggle("on", b.dataset.cat === "all"); });
      render();
    });
  });
})();
