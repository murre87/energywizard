// #1023: Docker-compose från webbsidan. Tre frågor (HA? MQTT? LAN?) och host-nätverk
// rätt från början, så sökningen i hemmet ser Husdata, Modbus och mDNS direkt.
// Plattformsmallar: Unraid, TrueNAS SCALE, Portainer och Proxmox LXC.
// Allt räknas i webbläsaren: inga svar skickas någonstans.
(function () {
  "use strict";

  const IMAGE = "ghcr.io/murre87/energywizard:latest";
  const ADDON = "https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fmurre87%2Fenergywizard";
  const PLATFORMS = ["docker", "unraid", "truenas", "portainer", "proxmox"];

  const TXT = {
    sv: {
      head: "EnergyWizard, genererad på murre87.github.io/energywizard",
      run: "Spara som docker-compose.yml i en tom mapp och kör: docker compose up -d",
      open: "Öppna sedan http://<datorns-adress>:8503. Startguiden frågar efter resten.",
      host: "host-nätverk: sökningen i hemmet ser Husdata, Modbus och mDNS på ditt LAN",
      bridge: "bridge-nät: bara de portar som står här syns, sökningen ser inte ditt LAN",
      ha: (w) => w === "docker" ? "Home Assistant i Docker på samma dator: guiden hittar den själv"
        : w === "other" ? "Home Assistant på en annan dator: guiden letar upp den på nätet"
        : "ingen Home Assistant: styrning direkt mot utrustningen",
      mqttHa: "MQTT: guiden föreslår Home Assistants broker, lösenordet stannar på servern",
      mqttNew: "egen MQTT-broker utan lösenord, bara för ditt LAN. Sätt lösenord om nätet delas med andra.",
      upd: "Watchtower: uppdaterar EnergyWizard var sjätte timme till senaste versionen, utan att fråga och utan automatisk återställning. Ta bort tjänsten (och etiketten) om du vill uppdatera själv, eller pinna en version i image-raden för att kunna gå tillbaka.",
      updOff: "Uppdatera själv: docker compose pull && docker compose up -d",
      haos: "Du kör Home Assistant OS eller Supervised. Använd tillägget i stället för Docker: en knapp, och token sköts automatiskt. Ärligt märkt: tillägget stöder amd64 och aarch64 (inte 32-bitars armv7) och har ännu inte körts mot en riktig Supervisor-installation — fungerar det inte, öppna ett GitHub-ärende med loggen.",
      addon: "Lägg till i Home Assistant",
      copied: "Kopierad",
      unverified: "Mallen är inte körd mot en riktig installation av den här plattformen. Fungerar den inte, öppna ett GitHub-ärende.",
      dockerHint: "Spara filen som docker-compose.yml i en tom mapp och kör: docker compose up -d",
      portainerHint: "I Portainer: Stacks → Add stack → Web editor. Klistra in filen, ge stacken ett namn och tryck Deploy the stack. Samma compose-fil som för vanlig Docker.",
      truenasHint: "På TrueNAS SCALE: Apps → Discover Apps → Custom App, eller Install via YAML. Byt ./data mot en dataset du skapat, till exempel /mnt/tank/apps/energywizard. Poolnamnet tank är bara ett exempel.",
      unraidXmlHint: "På Unraid: Docker → Add Container. Klistra in mallen, eller lägg XML-filen i /boot/config/plugins/dockerMan/templates-user/. Sökvägen /mnt/user/appdata/energywizard är Unraids vanliga appdata.",
      unraidComposeHint: "Unraid-mallen för en container räcker inte när en egen MQTT-broker eller Watchtower ska med. Filen är därför en compose med Unraid-sökvägar. Använd Compose Manager, eller skapa containrarna var för sig.",
      proxmoxHint: "Kör skriptet på Proxmox-värden: CTID=210 bash energywizard-proxmox.sh. Byt 210 mot ett ledigt id. Standardbryggan är vmbr0; sätt BRIDGE om din heter något annat. Skriptet skapar en oprivilegierad LXC med nesting, inte en privilegierad container.",
      unraidHead: "EnergyWizard för Unraid. Inte körd mot en riktig Unraid-installation.",
      truenasHead: "EnergyWizard för TrueNAS SCALE Custom App. Byt ./data mot din dataset. Inte körd mot en riktig TrueNAS-installation.",
      portainerHead: "EnergyWizard för Portainer-stack. Inte körd mot en riktig Portainer-installation.",
      proxmoxHead: "EnergyWizard Proxmox LXC-skript. Inte körd mot en riktig Proxmox-installation.",
    },
    en: {
      head: "EnergyWizard, generated at murre87.github.io/energywizard",
      run: "Save as docker-compose.yml in an empty folder and run: docker compose up -d",
      open: "Then open http://<computer-address>:8503. The setup guide asks for the rest.",
      host: "host network: the home search sees Husdata, Modbus and mDNS on your LAN",
      bridge: "bridge network: only the ports listed here are reachable, the search cannot see your LAN",
      ha: (w) => w === "docker" ? "Home Assistant in Docker on the same computer: the guide finds it itself"
        : w === "other" ? "Home Assistant on another computer: the guide looks for it on the network"
        : "no Home Assistant: control talks to the equipment directly",
      mqttHa: "MQTT: the guide suggests Home Assistant's broker, the password stays on the server",
      mqttNew: "own MQTT broker without a password, for your LAN only. Set a password if the network is shared.",
      upd: "Watchtower: updates EnergyWizard every six hours to the latest version, without asking and without automatic rollback. Remove the service (and the label) to update yourself, or pin a version in the image line so you can go back.",
      updOff: "Update yourself: docker compose pull && docker compose up -d",
      haos: "You run Home Assistant OS or Supervised. Use the add-on instead of Docker: one button, and the token is handled automatically. Honestly labelled: the add-on supports amd64 and aarch64 (not 32-bit armv7) and has not yet been run against a real Supervisor installation — if it does not work, open a GitHub issue with the log.",
      addon: "Add to Home Assistant",
      copied: "Copied",
      unverified: "This template has not been run against a real installation of this platform. If it does not work, open a GitHub issue.",
      dockerHint: "Save the file as docker-compose.yml in an empty folder and run: docker compose up -d",
      portainerHint: "In Portainer: Stacks → Add stack → Web editor. Paste the file, name the stack and press Deploy the stack. Same compose file as plain Docker.",
      truenasHint: "On TrueNAS SCALE: Apps → Discover Apps → Custom App, or Install via YAML. Replace ./data with a dataset you created, for example /mnt/tank/apps/energywizard. The pool name tank is only an example.",
      unraidXmlHint: "On Unraid: Docker → Add Container. Paste the template, or put the XML file in /boot/config/plugins/dockerMan/templates-user/. The path /mnt/user/appdata/energywizard is Unraid's usual appdata.",
      unraidComposeHint: "The Unraid template for one container is not enough when a broker of its own or Watchtower is included. The file is therefore a compose file with Unraid paths. Use Compose Manager, or create the containers separately.",
      proxmoxHint: "Run the script on the Proxmox host: CTID=210 bash energywizard-proxmox.sh. Replace 210 with a free id. The default bridge is vmbr0; set BRIDGE if yours has another name. The script creates an unprivileged LXC with nesting, not a privileged container.",
      unraidHead: "EnergyWizard for Unraid. Not run against a real Unraid installation.",
      truenasHead: "EnergyWizard for TrueNAS SCALE Custom App. Replace ./data with your dataset. Not run against a real TrueNAS installation.",
      portainerHead: "EnergyWizard for a Portainer stack. Not run against a real Portainer installation.",
      proxmoxHead: "EnergyWizard Proxmox LXC script. Not run against a real Proxmox installation.",
    },
  };

  const HINTS = {
    cs: {
      copied: "Zkopírováno",
      unverified: "Šablona nebyla spuštěna proti skutečné instalaci této platformy. Pokud nefunguje, otevřete issue na GitHubu.",
      dockerHint: "Uložte soubor jako docker-compose.yml do prázdné složky a spusťte: docker compose up -d",
      portainerHint: "V Portaineru: Stacks → Add stack → Web editor. Vložte soubor, pojmenujte stack a stiskněte Deploy the stack. Stejný compose jako pro běžný Docker.",
      truenasHint: "Na TrueNAS SCALE: Apps → Discover Apps → Custom App, nebo Install via YAML. Nahraďte ./data datasetem, který jste vytvořili, například /mnt/tank/apps/energywizard. Název poolu tank je jen příklad.",
      unraidXmlHint: "Na Unraidu: Docker → Add Container. Vložte šablonu, nebo dejte XML do /boot/config/plugins/dockerMan/templates-user/. Cesta /mnt/user/appdata/energywizard je obvyklé appdata Unraidu.",
      unraidComposeHint: "Šablona Unraidu pro jeden kontejner nestačí, když má být vlastní MQTT broker nebo Watchtower. Soubor je proto compose s cestami Unraidu. Použijte Compose Manager, nebo vytvořte kontejnery zvlášť.",
      proxmoxHint: "Spusťte skript na hostiteli Proxmox: CTID=210 bash energywizard-proxmox.sh. Nahraďte 210 volným id. Výchozí most je vmbr0; nastavte BRIDGE, pokud se jmenuje jinak. Skript vytvoří neprivilegované LXC s nesting, ne privilegovaný kontejner.",
    },
    fr: {
      copied: "Copié",
      unverified: "Le modèle n'a pas été exécuté contre une installation réelle de cette plateforme. S'il ne fonctionne pas, ouvrez un ticket GitHub.",
      dockerHint: "Enregistrez le fichier sous docker-compose.yml dans un dossier vide et lancez : docker compose up -d",
      portainerHint: "Dans Portainer : Stacks → Add stack → Web editor. Collez le fichier, nommez la stack et appuyez sur Deploy the stack. Même fichier compose que pour Docker simple.",
      truenasHint: "Sur TrueNAS SCALE : Apps → Discover Apps → Custom App, ou Install via YAML. Remplacez ./data par un dataset que vous avez créé, par exemple /mnt/tank/apps/energywizard. Le nom de pool tank n'est qu'un exemple.",
      unraidXmlHint: "Sur Unraid : Docker → Add Container. Collez le modèle, ou placez le XML dans /boot/config/plugins/dockerMan/templates-user/. Le chemin /mnt/user/appdata/energywizard est l'appdata habituel d'Unraid.",
      unraidComposeHint: "Le modèle Unraid pour un seul conteneur ne suffit pas quand un broker MQTT dédié ou Watchtower doit être inclus. Le fichier est donc un compose avec les chemins Unraid. Utilisez Compose Manager, ou créez les conteneurs séparément.",
      proxmoxHint: "Lancez le script sur l'hôte Proxmox : CTID=210 bash energywizard-proxmox.sh. Remplacez 210 par un id libre. Le pont par défaut est vmbr0 ; définissez BRIDGE s'il porte un autre nom. Le script crée un LXC non privilégié avec nesting, pas un conteneur privilégié.",
    },
    it: {
      copied: "Copiato",
      unverified: "Il modello non è stato eseguito su un'installazione reale di questa piattaforma. Se non funziona, apri una issue su GitHub.",
      dockerHint: "Salva il file come docker-compose.yml in una cartella vuota ed esegui: docker compose up -d",
      portainerHint: "In Portainer: Stacks → Add stack → Web editor. Incolla il file, dai un nome allo stack e premi Deploy the stack. Stesso file compose del Docker normale.",
      truenasHint: "Su TrueNAS SCALE: Apps → Discover Apps → Custom App, oppure Install via YAML. Sostituisci ./data con un dataset che hai creato, ad esempio /mnt/tank/apps/energywizard. Il nome del pool tank è solo un esempio.",
      unraidXmlHint: "Su Unraid: Docker → Add Container. Incolla il modello, oppure metti l'XML in /boot/config/plugins/dockerMan/templates-user/. Il percorso /mnt/user/appdata/energywizard è l'appdata abituale di Unraid.",
      unraidComposeHint: "Il modello Unraid per un solo container non basta quando servono un broker MQTT proprio o Watchtower. Il file è quindi un compose con i percorsi Unraid. Usa Compose Manager, oppure crea i container separatamente.",
      proxmoxHint: "Esegui lo script sull'host Proxmox: CTID=210 bash energywizard-proxmox.sh. Sostituisci 210 con un id libero. Il bridge predefinito è vmbr0; imposta BRIDGE se ha un altro nome. Lo script crea un LXC non privilegiato con nesting, non un container privilegiato.",
    },
    he: {
      copied: "הועתק",
      unverified: "התבנית לא הורצה מול התקנה אמיתית של הפלטפורמה הזו. אם היא לא עובדת, פתחו issue ב-GitHub.",
      dockerHint: "שמרו את הקובץ כ-docker-compose.yml בתיקייה ריקה והריצו: docker compose up -d",
      portainerHint: "ב-Portainer: Stacks → Add stack → Web editor. הדביקו את הקובץ, תנו שם ל-stack ולחצו Deploy the stack. אותו קובץ compose כמו ב-Docker רגיל.",
      truenasHint: "ב-TrueNAS SCALE: Apps → Discover Apps → Custom App, או Install via YAML. החליפו את ./data ב-dataset שיצרתם, למשל /mnt/tank/apps/energywizard. שם ה-pool tank הוא רק דוגמה.",
      unraidXmlHint: "ב-Unraid: Docker → Add Container. הדביקו את התבנית, או שימו את ה-XML ב-/boot/config/plugins/dockerMan/templates-user/. הנתיב /mnt/user/appdata/energywizard הוא ה-appdata הרגיל של Unraid.",
      unraidComposeHint: "תבנית Unraid למכולה אחת לא מספיקה כשצריך broker MQTT משלו או Watchtower. לכן הקובץ הוא compose עם נתיבי Unraid. השתמשו ב-Compose Manager, או צרו את המכולות בנפרד.",
      proxmoxHint: "הריצו את הסקריפט על מארח Proxmox: CTID=210 bash energywizard-proxmox.sh. החליפו את 210 במזהה פנוי. הגשר כברירת מחדל הוא vmbr0; הגדירו BRIDGE אם השם אחר. הסקריפט יוצר LXC לא פריבילגי עם nesting, לא מכולה פריבילגית.",
    },
    ja: {
      copied: "コピーしました",
      unverified: "このテンプレートは、このプラットフォームの実機インストールではまだ動かしていません。動かない場合は GitHub で issue を開いてください。",
      dockerHint: "空のフォルダに docker-compose.yml として保存し、docker compose up -d を実行してください。",
      portainerHint: "Portainer では Stacks → Add stack → Web editor。ファイルを貼り付け、スタック名を付けて Deploy the stack を押します。通常の Docker と同じ compose です。",
      truenasHint: "TrueNAS SCALE では Apps → Discover Apps → Custom App、または Install via YAML。./data を作成した dataset に置き換えてください。例: /mnt/tank/apps/energywizard。プール名 tank は例です。",
      unraidXmlHint: "Unraid では Docker → Add Container。テンプレートを貼るか、XML を /boot/config/plugins/dockerMan/templates-user/ に置きます。/mnt/user/appdata/energywizard は Unraid の通常の appdata です。",
      unraidComposeHint: "独自の MQTT ブローカーや Watchtower を含める場合、1 コンテナ用の Unraid テンプレートでは足りません。そのため Unraid のパスを使った compose になります。Compose Manager を使うか、コンテナを別々に作ってください。",
      proxmoxHint: "Proxmox ホストで実行します: CTID=210 bash energywizard-proxmox.sh。210 は空いている id に置き換えてください。既定のブリッジは vmbr0 です。別名なら BRIDGE を設定してください。スクリプトは特権コンテナではなく、nesting 付きの非特権 LXC を作ります。",
    },
    ro: {
      copied: "Copiat",
      unverified: "Șablonul nu a fost rulat pe o instalare reală a acestei platforme. Dacă nu funcționează, deschideți un issue pe GitHub.",
      dockerHint: "Salvați fișierul ca docker-compose.yml într-un folder gol și rulați: docker compose up -d",
      portainerHint: "În Portainer: Stacks → Add stack → Web editor. Lipiți fișierul, dați un nume stack-ului și apăsați Deploy the stack. Același compose ca pentru Docker simplu.",
      truenasHint: "Pe TrueNAS SCALE: Apps → Discover Apps → Custom App, sau Install via YAML. Înlocuiți ./data cu un dataset creat de dumneavoastră, de exemplu /mnt/tank/apps/energywizard. Numele pool-ului tank este doar un exemplu.",
      unraidXmlHint: "Pe Unraid: Docker → Add Container. Lipiți șablonul, sau puneți XML-ul în /boot/config/plugins/dockerMan/templates-user/. Calea /mnt/user/appdata/energywizard este appdata-ul obișnuit Unraid.",
      unraidComposeHint: "Șablonul Unraid pentru un singur container nu ajunge când trebuie inclus un broker MQTT propriu sau Watchtower. Fișierul este de aceea un compose cu căile Unraid. Folosiți Compose Manager, sau creați containerele separat.",
      proxmoxHint: "Rulați scriptul pe gazda Proxmox: CTID=210 bash energywizard-proxmox.sh. Înlocuiți 210 cu un id liber. Podul implicit este vmbr0; setați BRIDGE dacă are alt nume. Scriptul creează un LXC neprivilegiat cu nesting, nu un container privilegiat.",
    },
    zh: {
      copied: "已複製",
      unverified: "此範本尚未在該平台的真實安裝上執行。若無法使用，請在 GitHub 開 issue。",
      dockerHint: "將檔案存成空白資料夾中的 docker-compose.yml，然後執行：docker compose up -d",
      portainerHint: "在 Portainer：Stacks → Add stack → Web editor。貼上檔案、命名 stack，再按 Deploy the stack。與一般 Docker 使用同一份 compose。",
      truenasHint: "在 TrueNAS SCALE：Apps → Discover Apps → Custom App，或 Install via YAML。把 ./data 換成你建立的 dataset，例如 /mnt/tank/apps/energywizard。集區名稱 tank 只是範例。",
      unraidXmlHint: "在 Unraid：Docker → Add Container。貼上範本，或把 XML 放到 /boot/config/plugins/dockerMan/templates-user/。路徑 /mnt/user/appdata/energywizard 是 Unraid 常用的 appdata。",
      unraidComposeHint: "若要包含自有 MQTT broker 或 Watchtower，單一容器的 Unraid 範本不夠。因此檔案改為使用 Unraid 路徑的 compose。請用 Compose Manager，或分開建立容器。",
      proxmoxHint: "在 Proxmox 主機執行：CTID=210 bash energywizard-proxmox.sh。把 210 換成空閒的 id。預設橋接是 vmbr0；若名稱不同請設定 BRIDGE。腳本會建立帶 nesting 的非特權 LXC，而不是特權容器。",
    },
    is: {
      copied: "Afritað",
      unverified: "Sniðmátið hefur ekki verið keyrt gegn raunverulegri uppsetningu á þessum vettvangi. Ef það virkar ekki, opnaðu GitHub-mál.",
      dockerHint: "Vistaðu skrána sem docker-compose.yml í tómri möppu og keyrðu: docker compose up -d",
      portainerHint: "Í Portainer: Stacks → Add stack → Web editor. Límdu skrána, gefðu stackinu nafn og ýttu á Deploy the stack. Sama compose og fyrir venjulegan Docker.",
      truenasHint: "Á TrueNAS SCALE: Apps → Discover Apps → Custom App, eða Install via YAML. Skiptu ./data út fyrir dataset sem þú bjóst til, til dæmis /mnt/tank/apps/energywizard. Pool-nafnið tank er bara dæmi.",
      unraidXmlHint: "Á Unraid: Docker → Add Container. Límdu sniðmátið, eða settu XML í /boot/config/plugins/dockerMan/templates-user/. Slóðin /mnt/user/appdata/energywizard er venjulegt appdata á Unraid.",
      unraidComposeHint: "Unraid-sniðmát fyrir einn gám dugar ekki þegar eigin MQTT-miðlari eða Watchtower á að fylgja. Skráin er því compose með Unraid-slóðum. Notaðu Compose Manager, eða búðu gámana til sitt í hvoru lagi.",
      proxmoxHint: "Keyrðu skriftuna á Proxmox-vélinni: CTID=210 bash energywizard-proxmox.sh. Skiptu 210 út fyrir laust id. Sjálfgefna brúin er vmbr0; settu BRIDGE ef hún heitir annað. Skriftan býr til óprivilegerað LXC með nesting, ekki privilegeraðan gám.",
    },
    de: {
      copied: "Kopiert",
      unverified: "Die Vorlage wurde nicht gegen eine echte Installation dieser Plattform ausgeführt. Wenn sie nicht funktioniert, öffnen Sie ein GitHub-Issue.",
      dockerHint: "Speichern Sie die Datei als docker-compose.yml in einem leeren Ordner und führen Sie aus: docker compose up -d",
      portainerHint: "In Portainer: Stacks → Add stack → Web editor. Datei einfügen, Stack benennen und Deploy the stack drücken. Dieselbe Compose-Datei wie bei normalem Docker.",
      truenasHint: "Auf TrueNAS SCALE: Apps → Discover Apps → Custom App, oder Install via YAML. Ersetzen Sie ./data durch ein Dataset, das Sie angelegt haben, zum Beispiel /mnt/tank/apps/energywizard. Der Poolname tank ist nur ein Beispiel.",
      unraidXmlHint: "Auf Unraid: Docker → Add Container. Vorlage einfügen oder die XML-Datei nach /boot/config/plugins/dockerMan/templates-user/ legen. Der Pfad /mnt/user/appdata/energywizard ist das übliche Unraid-Appdata.",
      unraidComposeHint: "Die Unraid-Vorlage für einen Container reicht nicht, wenn ein eigener MQTT-Broker oder Watchtower dazugehört. Die Datei ist deshalb eine Compose-Datei mit Unraid-Pfaden. Nutzen Sie Compose Manager, oder legen Sie die Container einzeln an.",
      proxmoxHint: "Skript auf dem Proxmox-Host ausführen: CTID=210 bash energywizard-proxmox.sh. 210 durch eine freie Id ersetzen. Die Standardbrücke ist vmbr0; setzen Sie BRIDGE, wenn sie anders heißt. Das Skript erzeugt ein unprivilegiertes LXC mit nesting, keinen privilegierten Container.",
    },
    ar: {
      copied: "تم النسخ",
      unverified: "لم يُشغَّل هذا القالب على تثبيت حقيقي لهذه المنصة. إذا لم يعمل، افتح مسألة على GitHub.",
      dockerHint: "احفظ الملف باسم docker-compose.yml في مجلد فارغ ثم شغّل: docker compose up -d",
      portainerHint: "في Portainer: Stacks → Add stack → Web editor. الصق الملف، سمِّ الـ stack ثم اضغط Deploy the stack. نفس ملف compose المستخدم مع Docker العادي.",
      truenasHint: "على TrueNAS SCALE: Apps → Discover Apps → Custom App، أو Install via YAML. استبدل ./data بمجموعة بيانات أنشأتها، مثل /mnt/tank/apps/energywizard. اسم التجمع tank مثال فقط.",
      unraidXmlHint: "على Unraid: Docker → Add Container. الصق القالب، أو ضع ملف XML في /boot/config/plugins/dockerMan/templates-user/. المسار /mnt/user/appdata/energywizard هو appdata المعتاد في Unraid.",
      unraidComposeHint: "قالب Unraid لحاوية واحدة لا يكفي عند تضمين وسيط MQTT خاص أو Watchtower. لذلك الملف compose بمسارات Unraid. استخدم Compose Manager، أو أنشئ الحاويات كلّاً على حدة.",
      proxmoxHint: "شغّل السكربت على مضيف Proxmox: CTID=210 bash energywizard-proxmox.sh. استبدل 210 بمعرّف فارغ. الجسر الافتراضي vmbr0؛ عيّن BRIDGE إذا كان له اسم آخر. السكربت ينشئ LXC غير مميز مع nesting، وليس حاوية مميزة.",
    },
    id: {
      copied: "Disalin",
      unverified: "Templat ini belum dijalankan pada instalasi nyata platform ini. Jika tidak berfungsi, buka issue di GitHub.",
      dockerHint: "Simpan berkas sebagai docker-compose.yml di folder kosong lalu jalankan: docker compose up -d",
      portainerHint: "Di Portainer: Stacks → Add stack → Web editor. Tempel berkas, beri nama stack, lalu tekan Deploy the stack. Berkas compose yang sama seperti Docker biasa.",
      truenasHint: "Di TrueNAS SCALE: Apps → Discover Apps → Custom App, atau Install via YAML. Ganti ./data dengan dataset yang Anda buat, misalnya /mnt/tank/apps/energywizard. Nama pool tank hanya contoh.",
      unraidXmlHint: "Di Unraid: Docker → Add Container. Tempel templat, atau letakkan XML di /boot/config/plugins/dockerMan/templates-user/. Jalur /mnt/user/appdata/energywizard adalah appdata biasa Unraid.",
      unraidComposeHint: "Templat Unraid untuk satu kontainer tidak cukup jika broker MQTT sendiri atau Watchtower ikut. Karena itu berkasnya compose dengan jalur Unraid. Gunakan Compose Manager, atau buat kontainer secara terpisah.",
      proxmoxHint: "Jalankan skrip di host Proxmox: CTID=210 bash energywizard-proxmox.sh. Ganti 210 dengan id yang kosong. Bridge bawaan adalah vmbr0; setel BRIDGE jika namanya lain. Skrip membuat LXC tidak istimewa dengan nesting, bukan kontainer istimewa.",
    },
    vi: {
      copied: "Đã chép",
      unverified: "Mẫu này chưa được chạy trên bản cài đặt thật của nền tảng này. Nếu không chạy được, hãy mở issue trên GitHub.",
      dockerHint: "Lưu tệp thành docker-compose.yml trong thư mục trống rồi chạy: docker compose up -d",
      portainerHint: "Trong Portainer: Stacks → Add stack → Web editor. Dán tệp, đặt tên stack rồi nhấn Deploy the stack. Cùng tệp compose như Docker thông thường.",
      truenasHint: "Trên TrueNAS SCALE: Apps → Discover Apps → Custom App, hoặc Install via YAML. Thay ./data bằng dataset bạn đã tạo, ví dụ /mnt/tank/apps/energywizard. Tên pool tank chỉ là ví dụ.",
      unraidXmlHint: "Trên Unraid: Docker → Add Container. Dán mẫu, hoặc đặt XML vào /boot/config/plugins/dockerMan/templates-user/. Đường dẫn /mnt/user/appdata/energywizard là appdata thường dùng của Unraid.",
      unraidComposeHint: "Mẫu Unraid cho một container không đủ khi cần MQTT broker riêng hoặc Watchtower. Vì vậy tệp là compose với đường dẫn Unraid. Dùng Compose Manager, hoặc tạo từng container riêng.",
      proxmoxHint: "Chạy script trên máy chủ Proxmox: CTID=210 bash energywizard-proxmox.sh. Đổi 210 thành id còn trống. Cầu mặc định là vmbr0; đặt BRIDGE nếu tên khác. Script tạo LXC không đặc quyền có nesting, không phải container đặc quyền.",
    },
    pt: {
      copied: "Copiado",
      unverified: "O modelo não foi executado numa instalação real desta plataforma. Se não funcionar, abra um issue no GitHub.",
      dockerHint: "Guarde o ficheiro como docker-compose.yml numa pasta vazia e execute: docker compose up -d",
      portainerHint: "No Portainer: Stacks → Add stack → Web editor. Cole o ficheiro, dê um nome à stack e prima Deploy the stack. O mesmo compose do Docker normal.",
      truenasHint: "No TrueNAS SCALE: Apps → Discover Apps → Custom App, ou Install via YAML. Substitua ./data por um dataset que criou, por exemplo /mnt/tank/apps/energywizard. O nome do pool tank é só um exemplo.",
      unraidXmlHint: "No Unraid: Docker → Add Container. Cole o modelo, ou coloque o XML em /boot/config/plugins/dockerMan/templates-user/. O caminho /mnt/user/appdata/energywizard é o appdata habitual do Unraid.",
      unraidComposeHint: "O modelo Unraid para um contentor não chega quando entra um broker MQTT próprio ou o Watchtower. Por isso o ficheiro é um compose com caminhos Unraid. Use o Compose Manager, ou crie os contentores em separado.",
      proxmoxHint: "Execute o script no anfitrião Proxmox: CTID=210 bash energywizard-proxmox.sh. Troque 210 por um id livre. A bridge predefinida é vmbr0; defina BRIDGE se tiver outro nome. O script cria um LXC sem privilégios com nesting, não um contentor privilegiado.",
    },
  };

  const DOWNLOAD = {
    sv: "Ladda ner", en: "Download", cs: "Stáhnout", fr: "Télécharger", it: "Scarica",
    he: "הורדה", ja: "ダウンロード", ro: "Descarcă", zh: "下載", is: "Sækja",
    de: "Herunterladen", ar: "تنزيل", id: "Unduh", vi: "Tải về", pt: "Baixar",
  };

  function hintsOf(lang) {
    const key = String(lang || "sv").toLowerCase();
    if (HINTS[key]) return Object.assign({}, TXT.en, HINTS[key]);
    return TXT[key === "en" ? "en" : "sv"];
  }

  function tzSafe(tz) {
    return /^[A-Za-z_]+(\/[A-Za-z0-9_+-]+)*$/.test(tz || "") ? tz : "Europe/Stockholm";
  }

  function langOf(lang) {
    return lang === "en" ? "en" : "sv";
  }

  function platformOf(p) {
    return PLATFORMS.indexOf(p) >= 0 ? p : "docker";
  }

  function xmlEsc(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function shellQuote(s) {
    return "'" + String(s).replace(/'/g, "'\\''") + "'";
  }

  // a = {ha: "haos"|"docker"|"other"|"none", mqtt: "ha"|"new"|"none", lan: bool, update: bool, tz, lang, platform}
  function build(a) {
    const t = TXT[langOf(a.lang)];
    if (a.ha === "haos") return null;
    const host = !!a.lan;
    const platform = platformOf(a.platform);
    const L = [];
    L.push(`# ${t.head}`, `# ${t.run}`, `# ${t.open}`, `# ${t.ha(a.ha)}`);
    if (platform === "truenas") L.push(`# ${t.truenasHead}`);
    if (platform === "portainer") L.push(`# ${t.portainerHead}`);
    if (platform === "unraid") L.push(`# ${t.unraidComposeHint}`);
    if (platform !== "docker") L.push(`# ${t.unverified}`);
    L.push("services:", "  energywizard:", `    image: ${IMAGE}`, "    container_name: energywizard", "    restart: unless-stopped");
    if (host) {
      L.push(`    network_mode: host   # ${t.host}`);
    } else {
      L.push(`    # ${t.bridge}`, "    ports:", '      - "8503:8503"', '      - "8502:8502"');
    }
    const dataVol = platform === "unraid" ? "/mnt/user/appdata/energywizard:/data" : "./data:/data";
    L.push("    volumes:", `      - ${dataVol}`, "    environment:", `      - TZ=${tzSafe(a.tz)}`);
    if (a.mqtt === "new") L.push(`      - MQTT_HOST=${host ? "127.0.0.1" : "mosquitto"}`);
    if (a.mqtt === "ha") L.push(`    # ${t.mqttHa}`);
    if (a.mqtt === "new") L.push("    depends_on:", "      - mosquitto");
    if (a.update) L.push("    labels:", "      - com.centurylinklabs.watchtower.enable=true");
    if (a.mqtt === "new") {
      const mqttVol = platform === "unraid" ? "/mnt/user/appdata/energywizard-mosquitto:/mosquitto/data" : "./mosquitto:/mosquitto/data";
      L.push("", `  # ${t.mqttNew}`, "  mosquitto:", "    image: eclipse-mosquitto:2", "    container_name: energywizard-mosquitto",
        "    restart: unless-stopped", "    command: mosquitto -c /mosquitto-no-auth.conf", "    ports:", '      - "1883:1883"',
        "    volumes:", `      - ${mqttVol}`);
    }
    if (a.update) {
      L.push("", `  # ${t.upd}`, "  watchtower:", "    image: nickfedor/watchtower:latest", "    container_name: energywizard-watchtower",
        "    restart: unless-stopped", "    command: --label-enable --cleanup --interval 21600", "    volumes:",
        "      - /var/run/docker.sock:/var/run/docker.sock");
    } else {
      L.push(`# ${t.updOff}`);
    }
    return L.join("\n") + "\n";
  }

  function buildUnraidXml(a) {
    const t = TXT[langOf(a.lang)];
    const host = !!a.lan;
    const tz = tzSafe(a.tz);
    const net = host ? "host" : "bridge";
    const overview = xmlEsc(`${t.unraidHead} ${t.ha(a.ha)}. ${t.open}`);
    const L = [
      '<?xml version="1.0"?>',
      '<Container version="2">',
      "  <Name>EnergyWizard</Name>",
      `  <Repository>${IMAGE}</Repository>`,
      "  <Registry>https://github.com/murre87/energywizard/pkgs/container/energywizard</Registry>",
      `  <Network>${net}</Network>`,
      "  <Privileged>false</Privileged>",
      "  <Support>https://github.com/murre87/energywizard/issues</Support>",
      "  <Project>https://github.com/murre87/energywizard</Project>",
      `  <Overview>${overview}</Overview>`,
      "  <Category>Tools:</Category>",
      "  <WebUI>http://[IP]:[PORT:8503]/</WebUI>",
      '  <Config Name="Web UI" Target="8503" Default="8503" Mode="tcp" Description="Web dashboard" Type="Port" Display="always" Required="true" Mask="false">8503</Config>',
      '  <Config Name="App" Target="8502" Default="8502" Mode="tcp" Description="Mobile app" Type="Port" Display="always" Required="false" Mask="false">8502</Config>',
      '  <Config Name="Appdata" Target="/data" Default="/mnt/user/appdata/energywizard" Mode="rw" Description="Data" Type="Path" Display="always" Required="true" Mask="false">/mnt/user/appdata/energywizard</Config>',
      `  <Config Name="TZ" Target="TZ" Default="${xmlEsc(tz)}" Mode="" Description="Timezone" Type="Variable" Display="always" Required="false" Mask="false">${xmlEsc(tz)}</Config>`,
    ];
    if (a.mqtt === "new") {
      L.push(`  <Config Name="MQTT_HOST" Target="MQTT_HOST" Default="${host ? "127.0.0.1" : "mosquitto"}" Mode="" Description="MQTT broker" Type="Variable" Display="always" Required="false" Mask="false">${host ? "127.0.0.1" : "mosquitto"}</Config>`);
    }
    L.push("</Container>", "");
    return L.join("\n");
  }

  function buildProxmox(a) {
    const t = TXT[langOf(a.lang)];
    const yml = build(Object.assign({}, a, { platform: "docker" }));
    const tz = tzSafe(a.tz);
    return [
      "#!/usr/bin/env bash",
      `# ${t.proxmoxHead}`,
      `# ${t.unverified}`,
      `# ${t.proxmoxHint}`,
      "set -euo pipefail",
      'if ! command -v pct >/dev/null 2>&1; then',
      '  echo "pct saknas. Kör skriptet på Proxmox-värden."',
      "  exit 1",
      "fi",
      'CTID="${CTID:-}"',
      'BRIDGE="${BRIDGE:-vmbr0}"',
      'STORAGE="${STORAGE:-local-lvm}"',
      'if [[ -z "$CTID" ]]; then',
      '  echo "Ange ett ledigt container-id: CTID=210 bash energywizard-proxmox.sh"',
      "  exit 1",
      "fi",
      'if pct status "$CTID" >/dev/null 2>&1; then',
      '  echo "CTID $CTID används redan."',
      "  exit 1",
      "fi",
      'TEMPLATE="$(pveam list local 2>/dev/null | awk \'/debian-12-standard/ {print $1; exit}\')"',
      'if [[ -z "$TEMPLATE" ]]; then',
      '  echo "Hittade ingen debian-12-standard-mall i local. Kör: pveam update && pveam available --section system"',
      "  exit 1",
      "fi",
      'pct create "$CTID" "$TEMPLATE" --hostname energywizard --memory 2048 --cores 2 --net0 "name=eth0,bridge=${BRIDGE},ip=dhcp" --rootfs "${STORAGE}:8" --unprivileged 1 --features nesting=1,keyctl=1 --onboot 1',
      'pct start "$CTID"',
      "for i in 1 2 3 4 5 6 7 8 9 10; do",
      '  pct exec "$CTID" -- bash -lc "ping -c1 -W2 deb.debian.org >/dev/null 2>&1" && break',
      "  sleep 2",
      "done",
      'pct exec "$CTID" -- bash -lc "apt-get update && apt-get install -y ca-certificates curl gnupg && install -m 0755 -d /etc/apt/keyrings && curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc && chmod a+r /etc/apt/keyrings/docker.asc && echo \\"deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian bookworm stable\\" > /etc/apt/sources.list.d/docker.list && apt-get update && apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin"',
      'pct exec "$CTID" -- bash -lc "mkdir -p /opt/energywizard/data"',
      'cat > /tmp/energywizard-compose.yml << \'EWCOMPOSE\'',
      yml.replace(/\n$/, ""),
      "EWCOMPOSE",
      'pct push "$CTID" /tmp/energywizard-compose.yml /opt/energywizard/docker-compose.yml',
      `pct exec "$CTID" -- bash -lc ${shellQuote("cd /opt/energywizard && TZ=" + tz + " docker compose up -d")}`,
      'echo "EnergyWizard ska svara på port 8503 i containern. Öppna http://<container-adress>:8503"',
      "",
    ].join("\n");
  }

  function artifact(a) {
    if (a.ha === "haos") return null;
    const t = hintsOf(a.lang);
    const platform = platformOf(a.platform);
    if (platform === "unraid" && a.mqtt !== "new" && !a.update) {
      return { platform, filename: "energywizard-unraid.xml", mime: "application/xml", text: buildUnraidXml(a), hint: t.unraidXmlHint + " " + t.unverified };
    }
    if (platform === "unraid") {
      return { platform, filename: "docker-compose.yml", mime: "text/yaml", text: build(a), hint: t.unraidComposeHint + " " + t.unverified };
    }
    if (platform === "proxmox") {
      return { platform, filename: "energywizard-proxmox.sh", mime: "text/x-shellscript", text: buildProxmox(a), hint: t.proxmoxHint + " " + t.unverified };
    }
    if (platform === "truenas") {
      return { platform, filename: "docker-compose.yml", mime: "text/yaml", text: build(a), hint: t.truenasHint + " " + t.unverified };
    }
    if (platform === "portainer") {
      return { platform, filename: "docker-compose.yml", mime: "text/yaml", text: build(a), hint: t.portainerHint + " " + t.unverified };
    }
    return { platform: "docker", filename: "docker-compose.yml", mime: "text/yaml", text: build(a), hint: t.dockerHint };
  }

  if (typeof module !== "undefined") module.exports = { build, artifact, tzSafe, ADDON, PLATFORMS };
  if (typeof document === "undefined") return;

  function mount() {
    const form = document.getElementById("composeForm");
    if (!form) return;
    const lang = (document.documentElement.lang || "sv").toLowerCase();
    const t = hintsOf(lang);
    const out = document.getElementById("composeOut");
    const pre = document.getElementById("composeYaml");
    const haos = document.getElementById("composeHaos");
    const dl = document.getElementById("composeDownload");
    const hint = document.getElementById("composeHint");
    let tz = "Europe/Stockholm";
    try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || tz; } catch (e) { /* äldre webbläsare */ }
    function val(name) { const el = form.querySelector(`input[name="${name}"]:checked`); return el ? el.value : ""; }
    function render() {
      const a = { ha: val("ha"), mqtt: val("mqtt"), lan: val("lan") === "yes", update: val("update") === "yes", tz, lang, platform: val("platform") || "docker" };
      const art = artifact(a);
      haos.hidden = art !== null;
      out.hidden = art === null;
      form.querySelectorAll(".compose-docker-only").forEach((el) => { el.hidden = art === null; });
      if (hint) hint.hidden = art === null;
      if (art === null) return;
      pre.textContent = art.text;
      pre.setAttribute("aria-label", art.filename);
      if (hint) hint.textContent = art.hint;
      dl.download = art.filename;
      dl.textContent = (DOWNLOAD[lang] || DOWNLOAD.en) + " " + art.filename;
      if (dl.dataset.url) URL.revokeObjectURL(dl.dataset.url);
      dl.dataset.url = URL.createObjectURL(new Blob([art.text], { type: art.mime }));
      dl.href = dl.dataset.url;
    }
    form.addEventListener("change", render);
    document.getElementById("composeCopy").addEventListener("click", (ev) => {
      const btn = ev.currentTarget;
      if (navigator.clipboard) navigator.clipboard.writeText(pre.textContent).then(() => { btn.textContent = t.copied; }).catch(() => {});
    });
    document.getElementById("composeAddon").href = ADDON;
    haos.querySelector("[data-haos-text]").textContent = t.haos;
    render();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount); else mount();
})();
