<p align="center">
  <img src="assets/hub-wordmark.svg" alt="Aladin" width="420"/>
</p>

# Aladin

> Jedno okno kolem Claude Code — projekty v postranním panelu, každý otevřený jako vlastní tab se skutečným terminálem. Linux, Windows i macOS z jednoho kódu.

Aladin se dřív jmenoval **Claude Code Hub** — pod tím názvem ji ještě najdeš v názvu repa, balíčků a instalaček.

**Repo je jen instalačka.** Žádná data, žádné projekty, žádná paměť, žádné přihlašovací
údaje. Instalátor se podívá, co máš na disku ty, zapíše to do `~/.claude/hub-config.json`
a aplikace i slash příkazy pak čtou odtud.

📂 **Kolekce:** Ostatní
🖥 **Platforma:** Linux · Windows 10/11 · macOS
👤 **Autor:** [IT Brno](https://github.com/IT-Brno)

---

## O projektu

Claude Code se normálně spouští v terminálu, jeden projekt = jedno okno. Hub z toho
dělá jednu aplikaci:

- **Postranní panel** — seznam projektů z nastavených složek (typ, branch, počet
  nezacommitovaných souborů), hledání, tlačítko na libovolnou jinou složku.
  Pravý klik na projekt = Deploy, shell, otevřít složku.
- **Šířka panelů** — panel s chaty vlevo i panel Průběh vpravo jde na počítači
  roztáhnout tahem za okraj (dvojklik vrátí výchozí šířku) a tlačítkem v liště
  schovat; každé zařízení si to pamatuje (`hub/static/panely.js`).
- **Taby** — klik na projekt otevře **skutečný terminál** (pty + xterm.js), takže TUI
  Claude Code vypadá přesně jako v terminálu. Když session skončí, tab zůstane jako
  obyčejný shell. Taby jdou přejmenovat dvojklikem a přetáhnout myší.
- **Čtení místo terminálu** — v tabu s Claude Code je přes terminál konverzace
  jako text: co jsi napsal, co Claude odepsal, a každé volání nástroje jako
  jeden složený řádek („✎ upravil hub.css · +12 −11", „◉ přečetl hub.js ·
  240 ř."), který se klepnutím rozbalí. Čte se z přepisu, který si Claude Code
  o konverzaci sám vede, takže přibývá živě, jak pracuje. Jakmile se Claude na
  něco zeptá, čtení uhne a je vidět terminál i s kartou dotazu — a pak se zase
  vrátí. Jiný přepínač na terminál není — čtení je výchozí. Bublina na psaní je
  vidět hned po otevření tabu; co napíšeš, než Claude Code naběhne, počká
  a odejde samo. Klepnutí na konverzaci v panelu ji otevře rovnou v tabu
  (s historií nahoře), jen přečíst ji jde pravým tlačítkem / podržením.
  **Zprávy během práce** jsou vidět hned, jak je odešleš — pod bublinou stojí,
  kde zrovna jsou: *odesílá se* → *ve frontě, Claude ji zatím nevidí* →
  zařadí se do konverzace na místo, kde si ji Claude přečetl („✓ přečetl během
  práce"), stejně jako v oficiální appce. **Agenti** jsou karty: typ a úkol,
  jestli běží (točící se kruh a čas) nebo doběhli, poslední kroky naživo
  (z přepisu agenta), počet nástrojů a tokenů, zadání a výsledek. Agenti
  puštění najednou stojí pohromadě jako strom, a dokud někdo pracuje na
  pozadí, je na konci konverzace proužek, který k němu doskočí.
- **Bublina místo vstupního řádku** — spodek terminálu, kde Claude Code kreslí
  svoje vstupní pole, překryje chatovací bublina: pole na text, přepínač modelu,
  slash příkazy, příloha a režimy (Shift+Tab, Esc). Odeslané jde do stejného pty,
  takže Claude dostane přesně to, co by dostal z klávesnice. Jakmile se dole
  objeví dialog (výběr modelu, dotaz na oprávnění) nebo se odroluje nahoru,
  bublina se sama složí do proužku — nikdy nezakryje to, na co se máš dívat.
- **Dotaz jako karta** — když se Claude Code na něco ptá (důvěra ke složce, povolení
  příkazu nebo úpravy souboru), přenese se otázka z terminálu do karty přes celé okno:
  nadpis, text, příkaz nebo diff v rámečku a volby jako tlačítka. Odpovídá se myší
  i klávesnicí — terminál pod tím poslouchá dál. Tlačítkem **Terminál** jde karta
  odsunout a podívat se, jak dotaz nakreslil Claude Code.
- **Paměť se ukládá sama** — na nic se neklikne a `/save` ani `/project` psát
  nemusíš. Když se tab zavře, session skončí nebo je 20 minut ticho, Claude na
  pozadí projde, co se v konverzaci dělo, doplní poznámku k projektu (historie,
  TODO) a jen když to stojí za to, i jeden poznatek, chybu nebo úspěch. Hub pak
  ukáže hlášku „Paměť doplněna". Víc v [Paměť se ukládá sama](#paměť-se-ukládá-sama).
- **Zavření tabu se neptá** — do paměti se session uloží sama, takže křížek prostě
  zavře. Zeptá se jen tehdy, když agent zrovna pracuje a zavřením by se to utnulo.
- **Akční panel vpravo** — u tabu s Claude Code tlačítka posílají do chatu slash
  příkazy (`/status`, `/screenshot`, ve vývojářském režimu `/deploy` a `/push`).
  U holého terminálu se neukazuje, tam by příkaz skončil v bashi.
- **Reload nezabíjí session** — terminály běží v serveru, ne ve stránce. Když se okno
  načte znovu, hub se připojí zpátky k běžícím Claude session a dohraje jejich výpis.
- **Obrázky** — screenshot ze schránky (Ctrl+V) nebo soubor přetažený do tabu se uloží
  a do promptu se vypíše jeho cesta, takže si ho Claude rovnou přečte.
- **Diakritika** — háčky a čárky chodí přes vstupní metodu systému jako composition
  events; hub je bere na sebe (`hub/static/ime.js`), protože xterm.js je při rychlejším
  psaní slepuje a do řádku pak teče nashromážděný balast.
- **Průvodce prvním spuštěním** — vzhled, složky s projekty, kde bydlí paměť
  a jak se zálohuje. Umí napojit **existující Obsidian vault** (najde si ho sám,
  Obsidian si seznam vede) i stáhnout ho z gitu. Kdykoli později totéž pod ⚙.
- **Jeden Aladin** — v počítači, v prohlížeči i v telefonu je to tatáž aplikace.
  Kde chat běží (počítač, tvůj prostor na serveru, cizí prostor, firma), se vybírá
  **jen čipem dole u pole na psaní** — na úvodu, v chatu i na telefonu. Začatý chat
  své místo nemění; čip to řekne, nabídne pokračovat na serveru (nebo v počítači),
  když to jde, a založit nový chat jinde. Seznam vlevo ukazuje, kde který chat běží.
- **„+" tlačítka** — všude **Nový chat**. Holý terminál se ukazuje jen ve
  vývojářském režimu; v nastavení se dá schovat i zbytek.
- **Správa projektů** — u každého `⋯` s možnostmi: přejmenovat, zařadit do
  skupiny, dát fotku, přiřadit GitHub repo (samo se načte z `git remote`),
  archivovat, odebrat z panelu (složka na disku zůstane). Přidat se dá i složka
  mimo nastavené cesty.
- **Briefing projektu** — napíšeš vlastními slovy, o co jde, a uloží se do
  `CLAUDE.md` projektu, takže si to Claude Code přečte sám, jakmile ho otevřeš.
  Do cizího obsahu se nesahá, blok je ohraničený značkami. `/brief` z něj pak
  vytáhne strukturovaná fakta do poznámky v paměti.
- **Uvítání** — scéna podle denní doby, kde se naposledy dělalo, co zůstalo
  rozdělané a pár čísel o používání.
- **Statistiky** — kolik tokenů, kdy během dne píšeš, které projekty berou
  nejvíc, a commity z GitHubu. Počítá se z toho, co si Claude Code ukládá do
  `~/.claude`; nic se nikam neposílá.
- **Tipy pro tebe** — Aladin se dívá, jak ho používáš, a navrhuje, co by ti
  ušetřilo práci: totéž každé ráno → agent s plánem (předvyplněný), Gmail
  napojený, ale nepoužívaný → ukázkové zadání, obří chaty → nový chat, projekty
  bez briefingu, ruční Opus na drobnosti… Jeden tip na úvodu (Později / Už ne),
  všechny v Nastavení → O Aladinovi a ve Statistikách. **Rozbor mého
  používání** pošle vlastnímu Claudovi jen čísla (žádné texty zpráv) a vrátí
  3–5 návrhů (`hub/tipy.py`, `hub/static/tipy.js`).
- **Napojení (MCP)** — v nastavení je vidět, na co Claude Code dosáhne: konektory
  z účtu claude.ai i servery zaregistrované na stroji, u každého jestli opravdu
  odpovídá. Nečte se jen registrace — každý server se osloví, takže je poznat
  i ten, který je sice zapsaný, ale chce přihlásit. Pod seznamem je **katalog**:
  Google Workspace, Context7, Fetch, souborový systém, paměť, Clockify a další
  se napojí kliknutím — buď globálně, nebo jen do jedné složky.
- **Kdo vidí kterou firemní poznámku** — správci poznámek (pevný seznam lidí
  na serveru) u každé poznámky firemního Obsidianu vyberou, kdo ji vidí:
  tlačítkem u poznámky nebo pravým kliknutím na puntík v grafu. Kdo ji vidět
  nemá, nemá ji v prostoru vůbec — ani jeho Claude.
- **Složky ve firemním Obsidianu** — firemní trezor má `Lidé/<jméno>` (tvůj
  osobní Obsidian, vidíš ho jen ty a ukládá se rovnou), `Sdílené/<název>`
  (sdílené Obsidiany, vidí je jen jejich členové) a firemní složky. Správci
  poznámek u firemní složky vyberou, kdo ji vidí (tlačítko **Vidí…** u složky);
  platí to i na všechno, co do ní později přibude.
- **Jednoduchý režim** — aplikace se chová jako chat s Claudem: žádný terminál,
  modely, příkazy ani tokeny, srozumitelné texty a všechno na kliknutí.
  Všechno do detailu ukáže **vývojářský režim** — zapíná se jen v Nastavení → **O Aladinovi**. Na serveru
  je jednoduchý režim výchozí pro všechny.
- **Tým naklikáním** — admin v Nastavení → **Tým** pozve člověka (heslo vymyslí
  server), vytvoří nové heslo, zruší ověření při ztraceném telefonu, nastaví
  správce, určí, kdo smí nastavovat viditelnost firemních poznámek, zablokuje
  účet nebo odemkne zamčené přihlášení.
- **Reakce na zprávy** — jako ve WhatsAppu: pravé tlačítko na zprávě, smajlík v řádku
  pod odpovědí (u tvých zpráv vedle bubliny po najetí), na telefonu i podržení prstu. Fungují
  i kolegům ve sdíleném chatu a srovnají se mezi počítačem a serverem. Claude je
  dostane jako zpětnou vazbu s další zprávou a v nových chatech ví, které odpovědi
  se ti líbily a které ne (`hub/reakce.py`, data v `~/.claude/hub-reakce.json`)
- **Sdílené poznámky naklikáním** — tlačítko **+ Nové sdílené poznámky**, u každých
  pak ⋯ → kdo je vidí / odejít / smazat.
- **Pokračuje, kde jsi skončil** — zavřeš appku (na počítači) nebo se prostor na
  serveru uspí, a po dalším otevření jsou zpátky všechny taby, Claude v nich
  navazuje na svou konverzaci (`--resume`), vybraný je tab, na kterém jsi byl,
  a otevře se i poznámka v Obsidianu. Taby se ukládají i průběžně, takže
  obnova vyjde i po pádu. Stav z minula platí 14 dní.
- **Soubory v Obsidianu** — do své, sdílené i firemní složky nahraješ jakýkoli
  soubor (PDF, obrázky, tabulky…): tlačítko **Nahrát soubor** nebo přetažení
  na složku. Server znovu ověří právo, cestu i velikost (do 20 MB); soubory se
  jen stahují, nikdy se neotevírají jako stránka.
- **Sdílená napojení** — napojení na službu (WordPress, Ecomail s klíčem, jiné
  MCP) si nastavíš jednou a nasdílíš vybraným lidem. Klíče drží server, nikdo
  z nich je neuvidí; sdílení jde kdykoli zrušit.
- **Nastavení a Statistiky na dvě části** — **Server** a **Počítač**, v obojím
  stejně, ať je jasné, čeho se co týká. Bez počítače se část Počítač neukáže.
- **Přihlášení k serveru** — appka v počítači ho potřebuje, bez něj ukáže jen
  přihlašovací obrazovku. Výpadek serveru ani internetu přihlášeného nezastaví.
  Podrobně v [Přihlášení](#přihlášení).
- **Prostor na serveru** — vlastní projekty, paměť, napojení a chaty, které běží
  i s vypnutým počítačem. Podrobně níž.
- **Bez klíče API** — Claude v prostoru jede na vlastním předplatném Claude
  každého člověka. Appka ho propojí sama při prvním vstupu do prostoru,
  v prohlížeči stačí kliknout na Authorize.
- **Claude ze serveru na počítači** — Claude v prostoru na serveru sahá i na
  počítač, ze kterého se k prostoru přihlásíš: čte a hledá soubory, zapisuje,
  spouští příkazy a kopíruje soubory mezi počítačem a serverem. Zapíná se na
  počítači (vypnuto / jen čtení / plný přístup) a běží, dokud je appka
  otevřená. Když je počítač vypnutý, nechá mu Claude úkol na později — po
  zapnutí ho dodělá Claude v tabu na počítači. Podrobně v
  [Claude ze serveru na tvém počítači](#claude-ze-serveru-na-tvém-počítači).
- **Telefon** — hub se dá přes Tailscale otevřít i z mobilu (Android i iPhone):
  QR kód v nastavení, ikona na ploše, šuplík místo panelu a řádek kláves,
  ze kterého jde poslat Esc, Tab i šipky. Podrobně níž.
- **Dark/light** — řídí se motivem systému, přepínač v hlavičce.
- **Obsidian (volitelné)** — když máš vault, panel ukáže **Osobní Obsidian**
  s posledními poznámkami (learnings/errors/wins); na serveru k tomu **Firemní**
  a **Sdílené**. Poznámky jde v hubu i psát: editor se živým náhledem jako
  v Obsidianu ([[odkazy]] s našeptáváním, ==zvýraznění==, #štítky, úkoly) a graf
  poznámek s barvami a nastavením jako v originále. Vložené obrázky jsou vidět
  i při psaní. Na serveru jsou v liště dva taby — **Claude Code osobní**
  a **Claude Code firemní**; ve firemním Claude čte z firemního Obsidianu
  a zapisuje do něj rovnou, bez ptaní (osobní poznámky, hesla a napojení tam
  ale nepatří a hub je sám nenahraje). Osobní se ukládá samo a jde v něm poznámku **přejmenovat**
  (odkazy se opraví samy) i **smazat** (do koše `.trash` v trezoru); do
  firemního a sdílených se změna potvrzuje kartou. Bez vaultu se sekce
  vůbec nezobrazí.

## Jak to funguje

Okno je tenká slupka kolem lokální web appky — díky tomu je UI na všech systémech
jedno a totéž a liší se jen dvě věci pod ním:

```
  okno (chromium --app / WebKitGTK / prohlížeč)      telefon (PWA nebo .apk)
        │  http + websocket, jen 127.0.0.1, na token       │  https, jen v tailnetu
        │                                                  │
        └──────────────►  Python server  ◄─────────────────┘
                            (stdlib)  │
                                      ▼
                            pty ──► bash ──► claude
                             ├─ Linux/macOS: modul `pty` ze standardní knihovny
                             └─ Windows:     ConPTY přes pywinpty
```

- Server poslouchá **jen na 127.0.0.1** na náhodném portu a každý požadavek musí mít
  token, který se generuje při startu a předává se oknu v URL. Zvenčí se k němu nedá
  dostat.
- **Telefon** je druhý listener, který vzniká, jen když si ho zapneš — uvnitř
  [Tailscale](https://tailscale.com) sítě, s vlastním dlouhodobým tokenem.
  Podrobně v sekci [Telefon](#telefon-android-i-iphone).
- **Windows jede na Git for Windows** — `claude-wrapper.sh` i bashové slash příkazy
  (`/deploy`, `/ftp`, `/audit`) tak běží beze změny na všech systémech.
- Terminál je [xterm.js](https://xtermjs.org) přibalený v repu (`hub/static/vendor/`),
  PDF v okně kreslí [pdf.js](https://mozilla.github.io/pdf.js/) (Apache 2.0) tamtéž;
  nic se nestahuje z internetu za běhu.

## Požadavky

| Co | Proč | Kde |
|---|---|---|
| Python 3.9+ | běh aplikace (jinak jen standardní knihovna) | všude |
| [Claude Code CLI](https://code.claude.com/docs/en/setup) | vlastní účet, viz níže | všude |
| [Git for Windows](https://git-scm.com/downloads/win) | dodává `bash.exe` — bez něj se tab neotevře | **Windows (povinné)** |
| `pywinpty` | ConPTY terminál; instalačka ho doinstaluje sama | Windows |
| `truststore` | certifikát serveru ověří samotné Windows, ne kopie úložiště v Pythonu; instalačka ho doinstaluje sama | Windows, volitelné |
| chromium / WebKitGTK | okno bez adresního řádku (jinak se hub otevře jako záložka) | Linux, macOS |
| Node.js 20+ | jen pro volitelný Playwright MCP | všude |
| [Obsidian](https://obsidian.md/download) | paměť (`/save`, `/learn`, `/project`) a panel poznámek | volitelné, všude |
| [GitHub CLI](https://github.com/cli/cli#installation) | `gh auth login` → klonování a `/push` z čerstvého stroje | volitelné, všude |

Na Linuxu **už není potřeba GTK 3 ani VTE**. Chceš-li nativní okno bez prohlížeče:

```bash
sudo apt install gir1.2-webkit2-4.1     # nebo prostě chromium
```

## Instalace

### Stáhnout a spustit (doporučeno)

Jeden soubor pro tvůj systém — Python ani nic dalšího předem není potřeba.
Instalačka nainstaluje **jen appku** (chvilka, bez otázek) a otevře ji.
Všechno ostatní — Claude Code, na Windows Git, Node.js, prohlížeč pro Clauda,
Obsidian, GitHub CLI — nabídne průvodce v kroku **Co počítač potřebuje**:
u každé věci stav a tlačítko *Nainstalovat*, a když to samo nejde, příkaz
ke zkopírování s návodem, kam ho vložit. Totéž je kdykoli v **Nastavení →
Počítač** (`hub/vybava.py`, `hub/static/vybava.js`).

**Návod pro lidi krok za krokem: [INSTALACE.md](INSTALACE.md).** Web se stažením, rozšířeními a doplňky: https://aladin.brnenskaburzoazie.cz

| Systém | Soubor |
|---|---|
| **Windows** 10/11 | [Aladin-windows-x64.exe](https://github.com/IT-Brno/aladin/releases/latest/download/Aladin-windows-x64.exe) |
| **macOS** Apple Silicon (M1–M4) | [Aladin-mac-arm64.dmg](https://github.com/IT-Brno/aladin/releases/latest/download/Aladin-mac-arm64.dmg) |
| **macOS** Intel | [Aladin-mac-x64.dmg](https://github.com/IT-Brno/aladin/releases/latest/download/Aladin-mac-x64.dmg) |
| **Linux** (x86_64) | [Aladin-linux-x64.AppImage](https://github.com/IT-Brno/aladin/releases/latest/download/Aladin-linux-x64.AppImage) |
| **Android** | [Aladin-android.apk](https://github.com/IT-Brno/aladin/releases/latest/download/Aladin-android.apk) |

Instalačky nejsou podepsané certifikátem Microsoftu ani Applu, takže poprvé
se systém ohradí:

- **Windows:** modré okno „Systém Windows ochránil váš počítač" → *Další
  informace* → *Přesto spustit*. Instaluje se jen pro tebe, bez práv správce
  (do `%LOCALAPPDATA%\ClaudeCodeHub`). Git, Claude Code a další věci se
  doinstalují v průvodci (přes winget, u Gitu Windows jednou požádá
  o povolení).
- **macOS:** otevři `.dmg`, přetáhni *Claude Code Hub* do *Aplikací* a spusť.
  Když macOS napíše, že appku nejde ověřit: *Nastavení systému → Soukromí
  a zabezpečení* → dole *Přesto otevřít* (jen napoprvé).
- **Linux:** soubor označ jako spustitelný (vlastnosti souboru → *Povolit
  spouštění*, nebo `chmod +x Aladin-linux-x64.AppImage`) a spusť.
  Po instalaci je hub i v nabídce aplikací.

Další aktualizace už jdou z appky (Nastavení → O Aladinovi), instalačku znovu
stahovat není potřeba. Instalačky staví `.github/workflows/instalacky.yml`
ke každé vydané verzi, zdroj je v `packaging/`.

### Jedním řádkem v terminálu

Pro pokročilé a servery. **Na každém systému jiný**. Windows má PowerShell, ne bash:
`curl -fsSL … | bash` tam skončí na `A parameter cannot be found that matches
parameter name 'fsSL'`, protože `curl` je v PowerShellu jenom jiné jméno pro
`Invoke-WebRequest`.

### Linux a macOS

```bash
curl -fsSL https://raw.githubusercontent.com/IT-Brno/aladin/main/get.sh | bash
```

### Windows

V PowerShellu (**bez** práv správce):

```powershell
irm https://raw.githubusercontent.com/IT-Brno/aladin/main/get.ps1 | iex
```

Obojí stáhne repo do `~/.claude/hub-src` a spustí instalačku. Podruhé spuštěný
stejný příkaz hub **zaktualizuje**.

Zástupce **Claude Code** v nabídce Start spouští `pythonw.exe`, takže se vedle okna
neotevírá černá konzole; kdyby okno zůstalo prázdné, důvod je v
`%USERPROFILE%\.claude\hub.log`.

### Windows — co k tomu patří

| Co | Proč |
|---|---|
| **Git for Windows** | dodává `bash.exe`, na kterém stojí každý tab a všechny slash příkazy — bez něj se tab neotevře |
| **pywinpty** | ConPTY terminál; instalačka ho doinstaluje sama |
| **truststore** | certifikát serveru nechá ověřit Windows. Bez něj se Python drží kopie úložiště z okamžiku startu a jedna propadlá kotva (stará kopie ISRG Root X2 — stejné jméno jako ta platná) shodí i platný certifikát — hub hlásí „certificate has expired“ tam, kde prohlížeč stránku otevře |
| **Python 3.9+** | běh aplikace |

Zástupce **Claude Code** v nabídce Start spouští `pythonw.exe`, takže se vedle
okna neotevírá černá konzole. Schránka jede přes `Get-Clipboard` a `clip`;
`PRIMARY` (výběr myší) Windows nezná, takže tam prostřední tlačítko nevkládá.
Napojení paměti používá **křižovatku** (`mklink /J`), ne symlink — ten by chtěl
práva správce nebo vývojářský režim.

Kdyby okno zůstalo prázdné, důvod je v `%USERPROFILE%\.claude\hub.log`.

Když si chceš ověřit, že na tvém stroji sedí i to, co se z Linuxu vyzkoušet
nedá (odkazy na složku, ConPTY, jméno složky s pamětí), spusť:

```powershell
powershell -ExecutionPolicy Bypass -File "$env:USERPROFILE\.claude\tools\windows-check.ps1"
```

### Z klonu

```bash
git clone https://github.com/IT-Brno/aladin.git
cd claude-code-hub
bash install.sh                                          # Linux / macOS
powershell -ExecutionPolicy Bypass -File install.ps1     # Windows
```

### Co instalačka udělá

Zapíše, kde máš projekty a paměť, do `~/.claude/hub-config.json`, nakopíruje appku
do `~/.claude/` a vyrenderuje slash příkazy. Existující soubory zálohuje
(`*.backup-<datum>`).

Všechno, bez čeho by hub sice běžel, ale nebylo by s ním co dělat, **doinstaluje
sama** — otázka navíc byla hlavní důvod, proč instalace nebyla rychlá:

| Nasadí | Co udělá |
|---|---|
| **Obsidian** | `winget install Obsidian.Obsidian`, na Linuxu flatpak z Flathubu (jinak snap), na macOS `brew --cask` |
| **vault** | naklonuje ten tvůj z gitu, nebo založí `~/Obsidian/Claude-Brain` s `memory/`, `skills/` a rozcestníkem `MEMORY.md` — teprve tím se zapnou `/save`, `/learn`, `/project`, `/skill` |
| **GitHub CLI** | `winget install GitHub.cli` / apt / dnf / pacman / snap / brew, pak `gh auth login` + `gh auth setup-git` |
| **Playwright MCP** | prohlížeč pro Claude Code (~115 MB, potřebuje Node.js 20+) |
| **Clockify MCP** | volitelně, jen když zadáš API klíč (nebo ho máš v `CLOCKIFY_API_KEY`) |
| **hooky** | `Stop` (uloží stav session) a `SessionStart` (načte kategorie skillů z vaultu a stav minulé session) do `settings.json` |
| **skilly** | 571 hotových postupů z [paluba-market](https://github.com/IT-Brno/aladin-marketplace) do vaultu — existující složku nikdy nepřepíše |

Zeptá se jen na to, co uhádnout nejde:

- **kde máš paměť** — adresa vault repa, nebo Enter a založí prázdný,
- **bypass režim** — jestli má Claude přestat ptát se na potvrzení u každého
  příkazu a úpravy souboru. Rychlejší, ale běží bez brzdy; zapínej to jen na
  vlastním stroji. Kdykoli později `/permissions`.
- **přihlášení** do GitHubu a do Claude Code.

`settings.json` je tvůj: instalačka do něj jen **přidá**, co chybí, předtím ho
zazálohuje a vlastního hooku na stejnou událost se nedotkne. Rozbitý JSON nechá být.

| Přepínač | Co udělá |
|---|---|
| `--yes` / `-Yes` | bez otázek — doinstaluje, co jde, přihlášení a bypass přeskočí |
| `--minimal` | jen hub: nic nedoinstalovává, do `settings.json` nesahá |
| `--app --core` / `-App -Core` | to, co pouští instalačka ke stažení (od 2.154.0): appka, hooky a nastavení bez otázek, ale **žádné cizí programy** — ty nabídne appka v kroku Počítač |

Když něco nehraje:

```bash
python3 ~/.claude/claude-hub.py --doctor     # co na tomhle stroji je a co chybí
```

## Slash příkazy

Instalátor je vyrenderuje do `~/.claude/skills/<jméno>/SKILL.md` — **odsud si je
Claude Code 2.1+ načítá**; starší složka `~/.claude/commands/*.md` se v tomhle buildu
ignoruje (příkazy odtud hlásí „Unknown command"). Cesty v nich nejsou natvrdo, doplní
se z tvého konfigu při instalaci.

| Příkaz | Co dělá | Potřebuje vault |
|---|---|---|
| `/save` | uloží, co jsme právě dělali, jako poznámku do paměti | ✅ |
| `/learn <popis>` | uloží poznatek / chybu / úspěch podle klíčových slov | ✅ |
| `/project` | založí nebo aktualizuje poznámku k aktuálnímu projektu | ✅ |
| `/skill <název>` | načte skill z vaultu | ✅ |
| `/deploy` | nasadí projekt — FTP (`.ftp-deploy.json`) nebo git, auto-detekce | — |
| `/ftp` | FTP/FTPS/SFTP deploy, poprvé si vyžádá údaje | — |
| `/push` | commit + push na GitHub (nikdy force) | — |
| `/status` | přehled projektů a jejich git stavů | — |
| `/screenshot <url>` | screenshot webu (desktop + mobil) | — |
| `/audit <url>` | vizuální a technický audit webu | — |

`/save` a `/project` zůstávají pro ruční použití, ale potřeba nejsou: paměť se
ukládá sama (viz níž). Bez vaultu se čtyři paměťové příkazy vůbec neinstalují. Vlastní příkazy si přidáš jako další složku do `~/.claude/skills/`;
instalátor je nemaže.

## Paměť se ukládá sama

Dokud to bylo tlačítko, uložilo se jen to, na co si člověk vzpomněl. Teď to dělá
hook `hooks/memory-autosave.py`, který instalačka zapojí do `settings.json`
(vedle tvých vlastních hooků, nic nepřepíše):

| Kdy | Co se stane |
|---|---|
| Claude dopíše odpověď (`Stop`) | zapíše si, že session žije, a hlídá, až ztichne |
| 20 minut ticha | uloží, co od minula přibylo |
| `/exit`, `/clear`, Ctrl+D (`SessionEnd`) | uloží hned |
| zavřený tab nebo celé okno hubu | uloží session z toho tabu |

Uložení samo: z přepisu konverzace se poskládá výtah (zadání, co Claude
odpověděl, příkazy, commity, upravené soubory; strop 60 kB, i z přepisu o 5 MB
vyjde kolem 20 kB). Pak se na pozadí pustí `claude -p` bez okna, který podle
výtahu **doplní poznámku k projektu** (založí ji, když chybí) a jen když
se objevilo něco, co stojí za zapamatování, zapíše **jeden poznatek, chybu nebo
úspěch**. Nic nezdvojuje: napřed hledá existující poznámku a každý kus
konverzace zpracuje jednou.

**Pravidla uživatele** („PDF vždycky černě“) mají přednost: když je člověk změní,
přepíše se jejich poznámka (typ `feedback`) i řádek v `MEMORY.md`, takže stará
verze nikde nezůstane. Claude Code po zkrácení konverzace sám načte jen jednořádkový
rejstřík, proto hook `hooks/session-start.py` vrací při startu i po každém zkrácení
**celý text pravidel**, nejnovější první (nejvýš 7 000 znaků, zbytek vyjmenuje).
U konverzace nad 150 MB, která se zkracuje pořád dokola, poradí začít nový chat.

Aby to nebyla otrava ani díra do rozpočtu:

- **Drobnost se neukládá.** Otázka s odpovědí nebo samotné `/save` se přeskočí,
  aniž by se model vůbec volal.
- **Podřízený Claude je zavřený v paměti.** Běží bez hooků (`disableAllHooks`,
  jinak by jeho konec spustil ukládání znovu a třeba i zápis do Clockify), bez
  MCP, bez uložené session, jen s nástroji Read/Write/Edit/Glob/Grep. Zapisovat
  smí jen do složky paměti.
- **Cena:** jedno uložení změřené na skutečné session (model `sonnet`, zhruba
  100 s) vyšlo na $0,31–0,38. Strop je $3 (`--max-budget-usd`).
- **Vypnout** jde v ⚙ → Paměť. Tam je vidět i posledních pár uložení a co se zapsalo.

Stav leží v `~/.claude/hub-autosave/`: kam až se u které session došlo, a
v `log.jsonl` výsledky, ze kterých hub bere hlášku. Session v tabu se pozná podle
proměnné `HUB_TAB`, kterou hub dá každému tabu a Stop hook si ji zapíše.

## Telefon (Android i iPhone)

Hub běží dál na počítači — telefon je jen jeho okno. Claude Code je program nad
tvými soubory na disku, na iOS ho spustit nejde vůbec a na Androidu jen přes
Termux, takže „appka, co si nese Claudea s sebou" neexistuje. Zato UI hubu je
web, takže z mobilu vypadá a chová se stejně: projekty, běžící session, bublina
i karta s dotazem.

**Cesta dovnitř vede přes [Tailscale](https://tailscale.com)** — privátní síť
mezi tvými zařízeními. Na routeru se nic neotvírá, ven z tvé sítě nevede žádný
port a funguje to i z mobilních dat.

### Nastavení (jednou)

1. Nainstaluj Tailscale na počítač i na telefon a přihlas se na obou stejným
   účtem. Na počítači potom:

   ```bash
   tailscale up
   sudo tailscale set --operator=$USER    # aby hub směl sám nastavit `tailscale serve`
   ```

2. V hubu **Nastavení → Telefon → Zapnout přístup z telefonu**.
3. Ukáže se QR kód. Namiř na něj foťák telefonu a otevři odkaz.
4. V prohlížeči dej **Sdílet → Přidat na plochu**. Hub se od té chvíle otevírá
   jako aplikace na celou obrazovku a token si drží v cookie, takže se QR
   skenuje jenom poprvé.

### Jak se to připojuje

Hub zkusí dvě cesty a použije tu první, která projde:

| | Adresa | Kdy |
|---|---|---|
| `tailscale serve` | `https://<stroj>.<tailnet>.ts.net` | běžně — tailscaled drží certifikát, takže Android nabídne plnou instalaci na plochu |
| přímý bind | `http://100.x.y.z:8760` | když tailnet nemá zapnuté HTTPS certifikáty nebo `serve` nesmí běžet pod tvým účtem |

V obou případech poslouchá jen uvnitř tailnetu a každý požadavek musí mít token.
Okno na počítači si dál mluví se svým vlastním serverem na `127.0.0.1` —
zapnutí ani vypnutí telefonu se běžících session nedotkne.

**Na mobilu navíc:** postranní panel je šuplík, nad bublinou je řádek kláves
(Esc, Tab, ⇧Tab, ^C, šipky, ⏎ — z měkké klávesnice se jinak nezmáčknou),
podržení karty projektu zastupuje pravé tlačítko a když vyjede klávesnice,
terminál se přepočítá.

**Zaškrtávátko „nechat hub běžet i po zavření okna"** je tam kvůli tomu, že hub
se normálně vypne, jakmile se zavře poslední okno. Bez něj by se z telefonu
nebylo kam připojit, dokud si někdo u počítače hub nespustí.

### Sdílení do Aladina z jiných appek

Nainstalovaný Aladin (PWA na ploše) se na Androidu objeví v nabídce **Sdílet**
— u fotky v galerii, PDF v e-mailu, dokumentu ve Správci souborů, odkazu
v prohlížeči. Appka se otevře s otázkou **Kam to poslat?**: *Nový chat*,
otevřené chaty a nedávné chaty s hledáním. Po výběru se soubory nahrají na
hub a čekají spolu s textem nebo odkazem v bublině vybraného chatu — nic se
neodešle samo, dopíšeš, co s tím má Claude udělat.

- Obrázky (a PDF, text) jdou do `~/.claude/hub-images` jako vložený
  screenshot, ostatní dokumenty (Word, Excel, zvuk, video…) do
  `~/.claude/hub-prilohy` s původním názvem a příponou. Claude dostane cestu.
  Strop je 25 MB na soubor.
- Funguje v Chrome na Androidu s Aladinem nainstalovaným na plochu přes
  HTTPS (`tailscale serve`, prostor na serveru); přes holé `http://100.x…`
  se appka nainstalovat nedá, tím pádem ani sdílet. U appky nainstalované
  dřív se nabídka ukáže, až si Chrome při některém dalším spuštění stáhne
  nový manifest (bývá to do dne či dvou) — rychleji ji odebrat a přidat na
  plochu znovu.
- **iPhone to neumí:** Safari webovým appkám sdílení z jiných appek
  nedovolí (Web Share Target nepodporuje). Soubor se tam přiloží tlačítkem
  *Příloha* v bublině.
- Do obalu pro Android (.apk) sdílení zatím nevede — sdílej do PWA.

### Aplikace pro Android (.apk)

PWA na plochu stačí, ale kdo chce skutečnou instalačku, najde v
[`mobile/android/`](mobile/android) tenký obal (WebView + čtečka QR).
Je v každém vydání jako [Aladin-android.apk](https://github.com/IT-Brno/aladin/releases/latest/download/Aladin-android.apk)
(sestaví ho `.github/workflows/instalacky.yml`). Lokálně stačí Android SDK a
`gradle assembleRelease`.

Na iPhonu žádná .ipa nebude — bez placeného účtu Apple Developer se aplikace do
telefonu nedostane a PWA na ploše umí přesně totéž.

## Prostor na serveru

Na serveru s [bránou](gateway/README.md) má každý svůj **prostor** — vlastní
projekty, paměť, napojení i session Claude Code.

### Přihlášení

Appka v počítači bez přihlášení k serveru ukáže jen přihlašovací obrazovku a nový
chat nepustí ani přes své místní API (`hub/account.py`, `zamceno`; `Hub.open`):

1. Napiš adresu serveru a klikni **Přihlásit se**. Appka ověří, že je na ní opravdu
   server Aladina, a otevře prohlížeč.
2. V prohlížeči se přihlas (heslo a kód, Google, passkey), nebo si založ účet, a potvrď
   *Povolit*. Appka mezitím čeká a sama pokračuje. Když se prohlížeč neotevře, ukáže
   odkaz ke zkopírování.

Stejně to funguje všude: vypršelé přihlášení, Nastavení → *Účet* i další server. Kdo ještě
nemá dvoufázové ověření a server ho chce, zapne si ho cestou na téže stránce.

Co se nesmí stát:

- **Kdo byl přihlášený, zůstává** i po aktualizaci. Stačí přihlášení k jednomu
  z uložených serverů.
- **Výpadek nikoho nezamkne.** Bez odpovědi serveru se pracuje dál, nahoře je jen
  řádek, že server neodpovídá. Přihlášení se zahodí, až když ho brána výslovně
  odmítne (změna hesla, odhlášení všech zařízení, zrušený účet).
- **Odmítnuté přihlášení nic neutne.** Rozdělaná práce běží dál, rozepsaný text,
  zprávy ve frontě i naplánované úlohy počkají. Po přihlášení je všechno zpátky,
  i chaty otevřené před zavřením appky.
- V prostoru na serveru se nic dalšího nezamyká, přihlášení tam hlídá brána.

Čip dole u pole na psaní má nahoře přepínač. **Na počítači** chat počítá počítač, buď
sám, nebo s poznámkami a napojením z vybraného prostoru. **Na serveru** běží i s vypnutým
počítačem (prostory kolegů jsou pod jedním řádkem): okno se otevře rovnou ve vybraném prostoru a vezme s sebou rozepsaný text. Zpátky
vede *Počítač* v tomtéž čipu. Příště se appka otevře tam, kde skončila.

Jak to drží pohromadě:

- **Heslo appka nevidí**, píše se jen v prohlížeči. V `hub-config.json` je jen token zařízení (`gw_token`).
- **Tři pokusy, pak hodina pauza.** Po třech špatných pokusech (heslo i kód
  z aplikace dohromady) se přihlášení k účtu z téhle adresy na hodinu
  zablokuje; hláška předem řekne, kolik pokusů zbývá. Kolega ze stejné sítě se
  přihlásí dál. Dřív pomůže jen správce serveru:
  `claude-hub-admin zamky odemknout <e-mail>`.
- **Okno se přihlašuje jednorázovým kódem** s minutovou platností
  (`/gw/handoff`), ne tokenem v adrese, která by skončila v historii. Okno
  i appka drží tentýž token, takže *Odhlásit se* na serveru odhlásí i appku.
- **Hub na počítači běží dál**, dokud je okno otevřené — taby na počítači
  nezaniknou a cesta zpátky vede přes adresu, kterou appka předá ve fragmentu
  `#local=`. Fragment prohlížeč serveru neposílá, takže se nedostane do logů.
- Z příkazové řádky: `claude-hub.py --server=adresa` zapne otevírání na
  serveru, `--local` ho vypne.

### Claude v prostoru na tvém předplatném

Claude v prostoru nepotřebuje klíč API. Když ho brána nemá (nebo ho správce
tvému účtu nedal), propojí appka na počítači prostor s **tvým vlastním
předplatným Claude** (Pro, Max, Team, Enterprise) sama, při prvním vstupu do
prostoru:

1. Appka spustí `claude setup-token` a v prohlížeči se otevře stránka Claude.
2. Klikneš na **Authorize**. Nic víc — žádné kopírování, žádné nastavení.
3. Token (platí rok, jen na používání Clauda) jde rovnou bráně a Claude
   v prostoru na něm jede od dalšího startu prostoru; když v prostoru nikdo
   nepracuje, restartuje se hned.

Když se prohlížeč neotevře, karta ukáže odkaz a pole na kód ze stránky.
Všechno kolem předplatného je na jedné stránce ⚙ → Předplatné, na počítači
i v prostoru: nahoře věta, na čem se teď jede a jestli limit stačí, pod ní seznam
s e-mailem účtu, limity, *Upravit* a *Odebrat*. Kdo appku na
počítači nemá, přihlásí se v tabu Claude Code v prostoru sám.

- **Token se na počítači neukládá** — appka ho jen předá. U brány leží podle
  čísla účtu (`0600`) a do prostoru přijde jen tomu, komu patří, jako
  `CLAUDE_CODE_OAUTH_TOKEN`. V prostoru hub předvyplní, že je Claude Code
  nastavený, jinak by se i s tokenem ptal na motiv a přihlášení.
- **Předplatné má přednost** před klíčem API: kdo si ho připojil, jede na něm.
- **Předplatné serveru:** administrátoři můžou v ⚙ → Předplatné → *Celý server*
  přidat předplatné pro celý server a u každého člověka vidí a přepínají, na čem
  jede. Každý si pak v ⚙ → Předplatné vybere v jednom seznamu *Předplatné
  serveru* (limity společné), nebo některé svoje osobní. Podrobně
  `gateway/README.md`.

#### Víc předplatných a rychlé přepnutí

Kdo má účtů Claude víc (třeba Max v práci a Pro doma), může jich mít
v prostoru připojených víc a přepínat mezi nimi. Když jednomu ve čtvrtek dojde
týdenní limit, přepne se jedním klikem na druhé — a po obnovení limitu zpátky.

- **Přidání:** ⚙ → Předplatné → **+ Přidat předplatné**. V prostoru
  se otevře přihlášení Claude: přihlásíš se účtem, jehož předplatné přidáváš,
  klikneš na *Authorize* a vložíš kód ze stránky. Z appky na počítači totéž
  bez kódu (⚙ → Předplatné → *Chaty v mém prostoru na serveru*). Stránka Claude použije
  účet, kterým jsi v prohlížeči přihlášený na claude.ai — druhý účet přidáš
  přes odkaz otevřený v anonymním okně. Nové předplatné se hned zapne a appka
  se zeptá na název a e-mail. Z tokenu se e-mail zjistit nedá; když jsi tím účtem
  byl na počítači někdy přihlášený, doplní ho Aladin sám (`hub/ucet_claude.py`).
- **Limity u každého:** v seznamu je u každého předplatného skutečný limit
  od Anthropicu — kolik je vyčerpáno z týdne a z 5 hodin a kdy se obnoví.
  Ptá se brána (nejvýš jednou za 5 minut), token z ní neodejde; ven jdou jen
  procenta.
- **Přepnutí:** v seznamu *Použít*, v chatu u výběru modelu (*Předplatné:
  Max — práce ▸*) a na telefonu v nabídce ⋯. Nové zprávy jdou hned z nového
  předplatného; chaty, které zrovna pracují, doběhnou na původním a přepnou se,
  až skončí (stejně jako po připojení předplatného). Chat, ve kterém ještě nic
  nebylo, si staré přihlášení drží do zavření.
- **Návrh:** když má aktivní předplatné vyčerpáno přes 90 % týdne a jiné má
  volno, ukáže appka kartu *Přepnout na „Pro — doma“?*. *Teď ne* platí do
  obnovení limitu.
- **Upravit** (název a e-mail), **Odebrat** a **Připojit znovu** (když token brzy
  vyprší) jsou u každého předplatného; odebrat jde i přihlášení v počítači
  (odhlásí Claude Code) a vlastní klíč nebo přihlášení v prostoru. Po odebrání aktivního se zapne další v pořadí.
- U brány leží předplatná účtu v jednom souboru (`claude-predplatne/<id>.json`,
  `0600`); starý soubor s jedním tokenem se převede sám a aktivní token zůstává
  i ve starém tvaru, takže návrat na starší verzi brány nic nerozbije. Starší
  appka, která pošle nový token, pořád obnoví to aktivní (nepřidá druhé).
  `claude-hub-admin predplatne status` ukáže, kolik jich kdo má a na kterém jede.

**Na počítači** jde totéž pro Claude Code v tabech (⚙ → Předplatné).
Výchozí zůstává běžné přihlášení Claude Code (`/login`) —
kvůli němu se nic neukládá. Další předplatné (token z `claude setup-token`) se
uloží jen na tomhle počítači do `~/.claude/hub-predplatna.json` (`0600`) a nové
taby s Claude Code ho dostanou jako `CLAUDE_CODE_OAUTH_TOKEN`; *Statistiky*
pak ukazují limit vybraného. Soubor místo klíčenky: Python ji bez cizího balíčku
neumí a Claude Code sám drží své přihlášení na Linuxu i Windows stejně
(`~/.claude/.credentials.json`, `0600`). Claude ze serveru (`mcp__pocitac__*`)
ani stahování souborů na ten soubor nesáhne. Hooky a skripty, které si Claude
v tabu pustí (`claude -p`), jedou dál na běžném přihlášení.

### Spotřeba a týdenní limity (Statistiky → Tým)

Správce vidí, kdo kolik z Clauda čerpá za posledních 7 dní (odhad podle ceníku
API), a každému může nastavit **týdenní limit** — v USD, v **procentech**
předplatného, v **tokenech**, nebo v kombinaci:

- **Procenta** jsou skutečná procenta týdenního limitu předplatného od
  Anthropicu (předplatné připojené z appky i přihlášení přímo v prostoru).
  Sdílí-li jedno přihlášení víc lidí, dělí se podle podílu na ceně. Na klíči
  API procenta nejsou — počítá se podíl na spotřebě celého týmu.
- **Spotřeba z počítače se počítá taky.** Appka přihlášená k serveru posílá
  bráně každých 10 minut souhrn za týden (jen id sezení, dny a čísla, žádný
  obsah). Do limitu jde, když počítač jede na stejném předplatném jako
  prostor; chat přenesený na server se nepočítá dvakrát.
- **Stopka.** Limit se stopkou po překročení zastaví nové zprávy Claudovi
  v prostoru — z bubliny i z terminálu (hook `UserPromptSubmit`) — a na
  počítači na stejném předplatném zprávy z bubliny. Rozdělaná práce doběhne.
  Uvolní se sama (týden se posune / Anthropic obnoví týdenní limit), nebo když
  správce limit zvedne či klikne **Povolit do konce týdne**. Bez stopky limit
  jen upozorňuje pruhem nahoře.

Z příkazové řádky: `claude-hub-admin spotreba <e-mail> --limit 150 --procenta 50
--tokeny 2000000 --stopka`, `--povolit` (výjimka do konce týdne), `--bez-stopky`.

### Počítač počítá, chaty jsou i na serveru

Appka na počítači přihlášená k serveru nechává Clauda běžet **na počítači** —
výkon počítače, server odpočívá — a každý chat se po odpovědi sám zkopíruje do
tvého prostoru na serveru. Na telefonu ho tak hned vidíš a můžeš v něm
pokračovat; doma na počítači zase dokončíš, co jsi začal na telefonu.

- **Chat běží vždycky jen na jednom místě.** Otevřeš na telefonu chat, který
  běží na počítači → počítač nechá Clauda dopsat rozdělanou odpověď, tab zavře,
  pošle poslední řádky a chat převezme server (telefon mezitím ukazuje „Chat běží
  na počítači…“). Vypnutý počítač se nečeká. Opačně: na počítači jsou v seznamu
  i chaty ze serveru (zeměkoule u ikonky) — klepnutím si je počítač vezme, server
  je po dopsání odpovědi pustí a přepis se stáhne.
- **Kopírují se jen chaty**, ne soubory projektů. Claude na serveru na soubory
  počítače sáhne přes most (níž), když je počítač zapnutý.
- **Jak:** počítač každých 10 s pošle bráně jen nové celé řádky změněných
  přepisů (`hub/zrcadlo.py`, `/gw/zrcadlo/*`, token zařízení). Brána je zapíše
  rovnou do domova (`~/.claude/projects/<domov>/`) a `cwd` přepíše na složku
  serveru — prostor se kvůli tomu nebudí. Kde který chat běží, drží brána mimo
  domovy (`zrcadla/<id>.json`). Poprvé se kopírují chaty z posledních tří dnů.
- **Vypnout** jde v appce na počítači: ⚙ → Data a synchronizace → *Chaty na serveru*.

#### Agenti a skilly na obou místech

Přihlášený počítač ukazuje **agenty, týmy a úkoly z prostoru na serveru**, i když
je okno přepnuté na počítač (`hub/agenti_server.py`). Psaní agentovi jde do
stejného vlákna jako na serveru. Co existuje jen v počítači, zůstává vidět taky;
kdo na serveru žádné agenty nemá, má to jako dřív.

**Vlastní skilly a pluginy appky** se z počítače samy pošlou na server
(`hub/vybava_server.py`). Na serveru se nic nemaže a co jsi tam upravil, se
nepřepíše. Neposílá se složka s heslem nebo klíčem ani větší než 1,5 MB, skilly
od Anthropic server má sám. Vypnout: `"vybava_na_server": false` v
`~/.claude/hub-config.json`. Pluginy Claude Code z katalogu se takhle nepřenášejí.

#### Napojení ze serveru i na počítači

Když Claude počítá na počítači, má po ruce i napojení, která máš v prostoru na
serveru: Todoist, GitHub, Ecomail a další vlastní napojení, sdílená napojení,
kterých jsi členem, a **Aladin** (MCP brány: tvůj prostor, konverzace na
serveru, firemní a sdílený Obsidian, soubory a příkazy v prostoru).

- **Klíče zůstávají na serveru.** Appka zaregistruje v Claude Code za každé
  napojení jen most `server-<jméno>` (`tools/server_napojeni_mcp.py`), který
  zprávy posílá bráně s tokenem zařízení (`/gw/mcp-pc/volani`). Brána je vyřídí
  jako v prostoru: přidá uložené hlavičky nebo přihlášení OAuth (vypršelé
  obnoví), Ecomail pustí v sandboxu s tvým klíčem (`gateway/mcp_pc.py`).
- **Libovolný příkaz z nastavení se na bráně nespouští** — jen napojení na
  https adrese a ověřené balíčky (Ecomail, Meta). Mosty, které dávají smysl jen
  v prostoru (most na počítač, prohlížeč, Gemini), se nenabízejí.
- **Co máš i na počítači pod stejným jménem, použije Claude místní.** Napojení,
  které na serveru zmizí, appka zase odebere (jen ta, která sama přidala).
  Seznam se obnovuje při startu a každých 30 minut; nové napojení uvidí Claude
  v nově otevřených chatech.
- Přehled, vypínač a *Načíst znovu*: ⚙ → Účet → *Napojení ze serveru*.

### Claude ze serveru na tvém počítači

Claude v prostoru běží na serveru — ale projekty, dokumenty a programy máš
často pořád na počítači. Appka proto umí most: Claude v prostoru dostane
nástroje `mcp__pocitac__*` a přes ně sáhne i na počítač, ze kterého se
k prostoru přihlašuješ.

| nástroj | co udělá na počítači | přístup |
|---|---|---|
| `pocitace` | které počítače jsou připojené, systém, domovská složka | jen čtení |
| `slozka`, `precist`, `hledat` | výpis složky, čtení souboru po řádcích, hledání podle jména i obsahu | jen čtení |
| `stahnout` | zkopíruje soubor (i binární, do 15 MB) z počítače na server | jen čtení |
| `zapsat`, `upravit` | zápis souboru, nahrazení přesného textu | plný |
| `spustit` | příkaz v bashi (na Windows Git Bash, jinak cmd), limit až 10 minut | plný |
| `nahrat` | zkopíruje soubor ze serveru na počítač | plný |
| `sessions`, `session_cist` | běžící taby s Claude Code na počítači a co se v nich děje (jen novinky přes `dal`) | jen čtení |
| `session_napsat` | zpráva do běžící session, jako by ji napsal člověk | plný nebo souhlas |
| `procesy`, `oznameni` | seznam běžících programů; oznámení uživateli (okno appky + systém) | jen čtení |
| `ui_prvky`, `ui_klik`, `ui_psat` | tlačítka, nabídky a pole oken podle přístupnosti (AT-SPI, jen Linux): vypsat, kliknout podle názvu, psát do pole — přesnější než hádat z obrázku | souhlas |
| `snimek_obrazovky`, `schranka_cist`, `schranka_zapsat`, `otevrit` | obrazovka jako obrázek, schránka, otevření souboru / adresy ve výchozí aplikaci | plný nebo souhlas |

**Ptát se na souhlas (od 2.61).** Třetí stupeň mezi „jen čtení“ a „plný“: čtení a
`procesy`/`oznameni` jdou samy, vše ostatní (zápis, spuštění, snímek obrazovky,
schránka, otevírání) až po tvém kliknutí na kartě **Povolit jednou / na 30 minut /
Zamítnout**. Karta se ukáže v appce na počítači i v prostoru na serveru (rozhoduje
člověk přes bránu s cookie — Claude v prostoru ji nemá, takže si souhlas dát neumí).
Bez rozhodnutí do dvou minut je to „ne“. Přístup jde z prostoru změnit i bez
návratu do appky: ⚙ → Účet → *Tvůj počítač* → výběr stupně.

**Zapnutí.** Před prvním přechodem do prostoru se appka jednou zeptá, kolik
Claude ze serveru smí — **Vypnuto**, **Jen čtení**, nebo **Plný přístup**.
Změnit to jde kdykoli na počítači v ⚙ → Účet; tam je vidět i stav spojení a co
Claude ze serveru naposledy dělal. V prostoru ukazuje připojený počítač štítek
v hlavičce a ⚙ → Účet → *Tvůj počítač*; tlačítko *Změnit na tomhle počítači*
vrátí okno na chvíli do appky, kde se volba změní, a pak zpátky.

Jak to drží pohromadě:

- **Spojení staví počítač.** Hub na počítači se tokenem zařízení ptá brány
  dlouhými dotazy po HTTPS (`/gw/pocitac/poll`), jestli pro něj Claude nemá
  úkol, provede ho a výsledek pošle zpátky. Žádný port se neotevírá, žádný
  tunel — projde to každou sítí, kudy projde přihlášení k serveru.
- **Běží, jen když běží appka.** Zavřené okno nebo uspaný počítač = Claude
  v prostoru dostane „počítač není připojený".
- **Rozhoduje počítač.** Úroveň přístupu se ověřuje na počítači u každého
  úkolu znovu. Prostor na serveru ji změnit neumí (POST na `/api` hubu na
  počítači musí přijít z jeho vlastní stránky).
- **Přihlášení appky a Claude Code** (`hub-config.json`, `.credentials.json`)
  Claude ze serveru přečíst ani změnit nesmí. S **plným přístupem** ale může
  spouštět příkazy, a těm se to zakázat nedá — plný přístup znamená totéž, co
  Claude Code spuštěný na tom počítači.
- **Víc počítačů naráz** jde; Claude se pak zeptá, na kterém pracovat.
- Každý úkol se zapíše do `~/.claude/hub.log` (`počítač: run 'npm test' — ok`).

Na počítač tak dosáhne i ten, kdo spravuje server. Zapínej to jen u serveru,
kterému věříš.

#### Z počítače do sessions na serveru

Opačný směr: Claude Code na počítači dostane nástroje `mcp__server__*`
(`tools/server_mcp.py`, hub je napojí sám, když je appka přihlášená k serveru).
`sessions` ukáže běžící taby v tvém prostoru a jestli Claude pracuje,
`session_cist` jejich konverzaci (s `dal` jen novinky) a `session_napsat` pošle
zprávu jako člověk (s předponou `[z počítače]`). Jde jen do prostoru téhož
člověka (token zařízení, `/gw/prostor/volani`); jiné operace brána odmítne.

#### Úkoly na později

Počítač nemusí být zapnutý. Zadáš práci v prostoru, Claude tam připraví, co
jde, a počítači nechá **úkol**: zadání a přílohy (nástroj `nechat_ukol`).
Brána ho podrží, a jakmile otevřeš appku na počítači:

1. Appka si úkol stáhne do `~/.claude/hub-ukoly/<id>/` (zadání a `soubory/`).
2. **S plným přístupem a s „ptát se“** se hned otevře tab s Claude Code, který
   dostane zadání jako první zprávu a úkol dodělá. **S přístupem jen ke čtení**
   se ukáže karta se zadáním a úkol se spustí, až klikneš na *Spustit*.
3. V prostoru na serveru naskočí karta *Úkol běží na počítači* (nebo *čeká na
   počítači*) s tlačítkem, které okno přepne na počítač, přímo k úkolu.

- **Claude na počítači konverzaci ze serveru nevidí** — ví jen, co stojí
  v zadání. Claude v prostoru ho proto píše samostatně: co udělat, kde, s čím
  a jak poznat, že je hotovo. Když by šlo o mazání nebo přepsání něčeho, co
  zadání nezmiňuje, zeptá se.
- **Spustit ho umí jen počítač.** Prostor na serveru úkol jen nechá; otevřít
  tab na počítači neumí, stejně jako neumí změnit přístup. S přístupem
  *Vypnuto* si počítač úkoly vůbec nevyzvedne — počkají.
- **Kde úkol je**, vidí Claude v prostoru (`ukoly_pro_pocitac`) i ty: v prostoru
  ⚙ → Účet → *Tvůj počítač*, na počítači ⚙ → Účet → *Úkoly ze serveru*.
  Nevyzvednutý úkol jde zrušit (`zrusit_ukol`), převzatý zahodit na počítači.
- **Limity:** zadání do 8 000 znaků, přílohy do 15 MB a 20 souborů, nejvýš 20
  čekajících úkolů. Přílohy se na bráně smažou, jakmile si je počítač
  převezme; nevyzvednutý úkol propadne po měsíci.
- Úkol může mířit na konkrétní počítač (jméno); bez něj ho dostane první,
  který se připojí. Potřebuje appku 2.15.0 nebo novější — na starší Claude
  v prostoru upozorní.

#### Souhlas ze serveru u úkolů ze serveru (od 2.85)

Když Claude v tabu s úkolem ze serveru potřebuje souhlas — oprávnění k příkazu
nebo zápisu, odpověď na otázku (AskUserQuestion), schválení plánu
(ExitPlanMode) —, ukáže se ti to i **v prostoru na serveru jako karta**:
počítač, úkol a tab, co chce Claude udělat (příkaz, soubor, plán) a tlačítka
**Povolit / Zamítnout**, u otázky výběr odpovědi (i vlastní text). Funguje
i v telefonu. Dialog v terminálu na počítači visí zároveň a **platí první
odpověď** — odpovíš-li na počítači, karta na serveru do pár vteřin zmizí,
a naopak. Nic se samo nezamítá: dokud neodpovíš, Claude čeká (karta na
serveru vydrží den, dialog na počítači napořád).

- **Jak:** tab s úkolem startuje s `claude --settings=~/.claude/hub-povoleni-ze-serveru.json`
  — hook `PermissionRequest` (`tools/povoleni_hook.py`). Hook žádost ohlásí hubu
  na loopbacku (`/povoleni`, žeton jen pro ten jeden tab) a hub ji pošle bráně
  stejnou cestou jako ostatní žádosti o souhlas. Odpověď v terminálu hub pozná
  z přepisu konverzace (`tool_result` k témuž volání). `--permission-prompt-tool`
  se nehodí — Claude Code ho bere jen v neinteraktivním režimu (`-p`).
- **Režim oprávnění:** s **plným přístupem** běží tab jako každý jiný tady
  (režim podle nastavení Claude Code, bypass v nabídce Shift+Tab) — ptá se
  jen na otázky a plán. **S „ptát se“ a „jen čtení“** startuje v režimu
  `default` a **bez** `--allow-dangerously-skip-permissions`: zápis a příkazy
  se ptají a jedno Shift+Tab souhlas neobejde.
- **Kdo smí potvrdit:** jen přihlášený vlastník prostoru, se kterým je počítač
  spárovaný (cookie a stránka hubu, `/gw/pocitac/rozhodnout`). Claude v prostoru
  ani v tabu to neumí — žeton tabu žádost jen ohlásí a čeká. Každá žádost má
  náhodné id, patří jednomu tabu a platí jednou; druhá odpověď už nic nenajde.
- Po restartu hubu nebo pokračování v konverzaci zůstává tab tabem s úkolem
  (úkol si pamatuje id konverzace). Ručně otevřené taby se nemění.

### Vlastní obrazovka Aladina (i při zamčeném počítači)

Na zamčenou obrazovku se nedostane nikdo, ani Aladin. Na Linuxu má proto svoji:
neviditelný displej (`Xvfb`), na kterém otevírá weby, soubory i programy, kliká,
píše a fotí. Zámek se tím neobchází a myši ani oken uživatele se to netýká
(`hub/obrazovka.py`).

- **Potřebuje** `sudo apt install xvfb xdotool` a správce oken (stačí ten, který v systému je).
- **Z chatu na počítači** `python3 ~/.claude/tools/obrazovka.py` (`otevrit`, `program`, `prvky`, `klik`,
  `psat`, `klavesa`, `snimek`, `zavrit`), **ze serveru** nástroj `obrazovka`; platí pro něj stejný souhlas
  jako pro snímek obrazovky a klikání.
- Prohlížeč na ní má **vlastní profil** bez přihlášení a programy nehrají zvuk. Po hodině klidu se zavře.
- **Okna uživatele** jdou i pod zámkem přečíst a vyfotit (`plocha`, `plocha <název>`), přes přístupnost jde
  vyplnit pole a stisknout tlačítko. Rozbalovací nabídky a klávesy zámek nepustí — na to je vlastní obrazovka.

### Notebook na baterii

*Nastavení → O Aladinovi.* **Nenechat počítač usnout** platí i na baterii. Xfce si víko a nečinnost řídí samo,
appka mu je proto na tu dobu přepne (víko jen zamkne) a po vypnutí volby vrátí původní hodnoty
(`hub/pozadi.py`). Na Windows a macOS zavřené víko dál řídí systém.

**Hlídat baterii** (`hub/baterie.py`, výchozí zapnuto): při 20 % upozorní, při 10 % pošle pracujícím chatům
pokyn uložit a skončit, po dvou minutách zbylé přeruší, taby zapíše na disk a počítač se smí uspat.
Naplánované úlohy a zprávy ve frontě počkají na nabíječku. Pak se ukáže karta s tlačítkem **Pokračovat**;
samo se nic nerozjede. Hranice jdou změnit.

### Nastavení

Dvě skupiny: **Server** a **Počítač** (`kde` v `settings.js`, stejně ve Statistikách). V appce v počítači jsou
u serveru *Účet* a *Data a synchronizace*, zbytek platí pro počítač: *Vzhled, Chat, Odpovědi a paměť, Hlas, Oznámení,
AI modely, Napojení a pluginy, Tento počítač, O Aladinovi*. V prostoru platí pro server všechno kromě stránky
*Tvůj počítač*, která je v nabídce jen, když nějaký připojený je. Nad nadpisem stránky stojí, čeho se týká.
Každá volba je na jednom místě. **Hledat v nastavení** najde i jednotlivou volbu a skočí přímo na ni. Oranžová
tečka u stránky znamená, že na ní něco čeká. Staré názvy stránek v odkazech fungují dál (`STARE` v `settings.js`).

### Lišta prostorů

Vlevo v panelu s chaty je pruh koleček: **Vše** (chaty odevšad), tvůj počítač, tvůj prostor na serveru,
firmy, prostory kolegů a **+** pro další server. Klik přepne seznam chatů i místo nových chatů, číslo říká,
kolik otevřených chatů čeká na tebe, zelená tečka, že tam něco pracuje. Pořadí si upravíš přetažením
(na telefonu kolečko nejdřív podrž) nebo pravým tlačítkem; pamatuje si ho každé zařízení zvlášť.

Náhled Google souborů v chatu ukazuje tabulku se vzhledem z Googlu (barvy, šířky, sloučené buňky,
záložky listů) a dokument jako stránku.

### Tabule

Dole je pole na zprávu: píše se rovnou z klávesnice, mikrofon diktuje a vedle něj jde Aladinovi zavolat. Diktovat
jde i do otevřeného lístečku. Dvojklik do prázdna založí text, psaní nad vybraným tvarem píše do něj. Zkratky
nástrojů jsou **Alt + písmeno**. Bez nové kresby se pošle jen text; odpovědi jsou vpravo v **Rozhovoru**.

**Obrázky** se vkládají Ctrl+V, přetažením nebo tlačítkem; Aladin je tam dává z disku sám. **Šipky** se chytnou
tvaru a drží se ho. **Kopie** jsou Ctrl+C / Ctrl+V a Ctrl+D, **šablony** jsou schéma, myšlenková mapa a náčrt
obrazovky. **Víc prvků** vybereš tažením rámu, Shift+klikem nebo Ctrl+A; šipku přepojíš tažením za konec.
Přepínač nahoře založí **samostatnou tabuli**, která nepatří chatu, a po přihlášení k serveru ji jde **nasdílet**
lidem z týmu (brána, `gateway/tabule_sdilene.py`): kreslí všichni naráz, změny se slučují po prvcích.

### Sdílení chatu

Nabídka chatu → **Sdílet chat…** Všechno je v jednom okně a ukládá se hned:

- **Lidé** — kolegové a skupiny, každý píše nebo jen čte.
- **Odkaz** pro kohokoli bez účtu, volitelně s **heslem** a **platností** (1, 7 nebo 30 dní). Změna hesla odhlásí
  všechny, **Vyměnit** starý odkaz zneplatní.
- **Kdo odkaz otevřel** — jméno, které si host napsal, prohlížeč, kdy tu byl naposled, kolik napsal zpráv a jestli se
  právě dívá. U každého jde nastavit *píše*, *jen čte* nebo *nemá přístup*; platí to hned. Host nemá účet a pozná se
  podle prohlížeče, takže z jiného zařízení přijde jako někdo nový. Úplně ho odřízne nový odkaz nebo nové heslo.
- **Když píše někdo jiný, Aladin smí** — *Jen si povídat*, *Vybrané* (soubory projektu, Obsidiany ke čtení,
  napojení, skilly, příkazy), nebo *Všechno jako já*. Když píše majitel, neomezuje se nic.

Zákaz hlídá aplikace před každým nástrojem, i u pomocných agentů a v režimu bez ptaní (`hub/sdileni.py`,
`tools/sdileni_hook.py`). Kroky se zamčenými věcmi ostatní v chatu vidí jen jako „Skrytý krok“ a kopii chatu si
udělat nemůžou. Odpovědi vidí každý, komu je chat sdílený. S povolenými **příkazy** se dá na počítači dostat ke
všemu, proto jsou zvlášť. Chaty sdílené před verzí 2.203.0 zůstávají na *Všechno jako já*.

### Agenti, týmy a úkoly

Stránka **Agenti** má dvě části, **Agenti** a **Úkoly**; v levém panelu je k tomu sekce nad Chaty
(Nastavení → Přizpůsobit → *Agenti v panelu vlevo*). Kdo má aspoň jednoho agenta, má ji zapnutou.

- **Tým** je řada agentů se šipkami, co si předávají (`hub/tymy.py`, `hub/static/tymy.js`). Má jeden společný
  rozhovor: na zprávu odpoví, koho se týká (vybere Haiku podle popisů agentů), `@jméno` osloví jen někoho.
  Agenti odpovídají po sobě a vidí, co už řekli ostatní; kolegu si umí zavolat sami, nejvýš dvakrát za sebou.
- **Lidé v týmu** (jen na serveru, `gateway/tymy.py`): zakladatel přidá kolegy, ti píšou do stejného rozhovoru.
  Běží to v jeho prostoru a z jeho limitu. Co smí agent, když píše kolega, je stejné jako u sdíleného chatu;
  výchozí je „jen si povídat“. Starší zprávy a práci na pozadí kolega vidí, jen když to zakladatel zapne.
- **Úkoly**: co čeká na tebe, co dělá agent, na koho se čeká a co je dnes hotové. U bodu vybereš řešení,
  napíšeš vlastní, upravíš a pošleš hotovou odpověď, nebo ho předáš jinému agentovi. Víc rozhodnutí odejde naráz.
  Agent bod zapíše blokem ```` ```otazka ````, ```` ```odpoved ```` nebo ```` ```ceka ```` (přesný tvar má `POKYN_BODY`).
- Vlastní spouštěč agentů může výsledky psát do `~/.claude/hub-agenti/<id>/behy.json`, uvidíš je u agenta i v týmu.

### Widget na ploše
Nastavení → Počítač → **Widget na ploše** (Windows, Mac i Linux): malé okénko s polem
pro nový chat a s posledními chaty ve stejných barvách jako v hlavním okně. Napíšeš
zprávu, Enter ji pošle do nového chatu; klik na chat ho otevře v Aladinovi. Okénko jde
přetáhnout, zvětšit a špendlíkem připnout nad ostatní okna, polohu si pamatuje.
Ukáže se i po zapnutí počítače. Dokud je na ploše, Aladin běží na pozadí
(`hub/widget.py`).

### Okamžité povely
Pole na úvodu a widget udělají krátké povely hned, bez chatu a bez limitu: „ztlum“, „hlasitost na 40“,
„otevři Spotify“, „zamkni počítač“, „kolik mám baterky“, „počasí v Brně“, „minutka na 10 minut“,
„připomeň mi za 20 minut pečení“. Povel je jen celá věta, která přesně sedí; všechno ostatní jde Claudovi
jako dřív a z karty s výsledkem jde povel poslat Claudovi tlačítkem *Poslat Aladinovi*. Připomínky zazní,
jen když Aladin běží. Vypínač: Nastavení → Počítač → **Okamžité povely** (`hub/povely.py`, `hub/pripominky.py`).

### Rozložení okna

Pravý panel → **Rozložení** nebo *Nastavení → Vzhled → Upravit rozložení*. Bloky pravého panelu
(Úkol, Postup, Soubory, Rychlé akce, sekce pluginů…) se přetáhnou do kteréhokoli sloupce, nad nebo pod chaty
i chat. Za spodní okraj se mění výška, v řadě u chatu za pravý i šířka, dvojklik na okraj velikost vrátí.
Prohodit jdou i celé sloupce a horní lišta může být dole. Šipky posouvají označený blok, **Esc** úpravy zavře.

Ukládá se do `hub-config.json` (klíč `rozlozeni`, `hub/rozlozeni.py`), šířky sloupců zvlášť v každém zařízení.
Tlačítka z horní lišty a z nabídky nad chaty jdou přeskládat, přetáhnout z jedné do druhé a křížkem
(nebo klávesou Delete) odložit; odložená čekají v pruhu dole. Nastavení odložit nejde.

Výchozí okno klíč nemá. Na telefonu (do 820 px) se rozložení nepoužívá.

### Nahrávání obrazovky

Kolečko v horní liště nahraje obrazovku i s mikrofonem do `Videa/Aladin` (`hub/nahravani.py`, přes `ffmpeg`).
Video zůstává jen v počítači a délka není omezená. V chatu stačí říct „nahrávej“: Claude použije
`python3 -m hub.nahravani start` / `stop`. Na Windows se nahrává bez zvuku; Linux potřebuje plochu X11.

### Profilovka

*Nastavení → Účet → Profilovka.* V základu je to obrázek uživatele z počítače (Linux `~/.face` a AccountsService,
macOS a Windows účet v systému). Vlastní se po výběru ořízne; na Linuxu jde tlačítkem dát i do systému, původní
zůstane v `~/.claude/hub-profilovka-puvodni`. Prostor na serveru má svou (`gateway/profilovky.py`) a z počítače
se tam pošle jen tlačítkem **Použít i na serveru**.

### Místo na serveru a oznámení

Disk serveru je jeden pro všechny, takže každý prostor má **limit** (výchozí
3 GB) a v ⚙ → **Úložiště** je vidět, kolik zabírá a čím: koláč po
kategoriích (Chaty Clauda, Mezipaměti, Projekty a složky, Obsidian, Stažené,
Programy a nastavení, Ostatní), ukazatel limitu, největší složky a **co jde
uvolnit** — staré mezipaměti, node_modules a .venv v projektech, na které se
dlouho nesáhlo, stejné kopie souborů, staré archivy a snímky obrazovky.
**Uklidit s Claudem** otevře nový chat, kterému to přijde jako zadání; Claude
velikosti ověří, navrhne seznam a **před mazáním se zeptá**. Sám se nic nemaže.

- **Jednou týdně** se každému samo otevře okno **Co z tohohle můžeme smazat?**
  Zaškrtneš, co už nepotřebuješ, a je to pryč. Dočasné věci zmizí hned, složky
  a soubory počkají týden v koši. Kdykoli jindy je okno v ⚙ → Úložiště, kde se
  dá i vypnout a kde jde věci z koše vrátit.
- **Každou noc** (od 3:00) brána sloučí stejné soubory v mezipamětech napříč
  lidmi, přepočítá místo a komu dochází (od 80 % limitu) nebo kdo má přes 1 GB
  k uvolnění, tomu pošle **oznámení**. Text i zadání pro Clauda napíše Claudík
  (`claude -p` na bráně), bez něj šablona. Nejvýš jedno oznámení o místě za
  4 dny, dřív jen když se stav zhorší.
- **Zvonek** v liště (na serveru, i v telefonu) ukazuje oznámení s počtem
  nepřečtených. **Vyřešit s Claudem** otevře nový chat a pošle mu zadání,
  **Zavřít** oznámení schová. Zavřená jsou ještě měsíc pod „Starší“.
- **Admini** vidí v ⚙ → Úložiště celý disk (systém, zálohy, lidé, volno), lidi
  s limity (klik = jejich koláč) a tlačítka Přepočítat / Sloučit mezipaměti /
  Poslat oznámení teď. V ⚙ → **Oznámení** pošlou oznámení vybraným lidem
  (i s tlačítkem pro Clauda) a vidí, kdo co dostal, kdy si to přečetl, klikl
  na Clauda nebo zavřel — a kolik zabíral tehdy a teď.
- **Slučování** (hardlinky) se týká jen mezipamětí a nainstalovaných nástrojů,
  do kterých nikdo nepíše (`~/.local/share/uv`, Playwright, Puppeteer, modely
  Hugging Face, archivy npm), soubor musí být bajt po bajtu stejný a mít stejného
  vlastníka a práva. Sloučený je jen ke čtení; dokumenty, projekty, chaty
  a Obsidiany se nikdy nesloučí. Každé sloučení je v záznamu a jde vrátit.
  Podrobně v [gateway/README.md](gateway/README.md#místo-na-disku-úklid-a-oznámení).

### Cloud: Google Disk a OneDrive v prostoru

V ⚙ → **Úložiště → Cloud** si každý připojí svůj **Google Disk** (jedním
klikem z napojení Google, které už má) nebo **OneDrive** (přihlášení u
Microsoftu, osobní i firemní účet), klidně oba. V prostoru se objeví jako
složka `~/Cloud/Google Disk` / `~/Cloud/OneDrive`:

- **Zdroj podkladů** — Claude v ní čte a hledá jako v každé jiné složce
  (ví o ní z bloku v `~/.claude/CLAUDE.md`), velké výstupy ukládá rovnou tam.
- **Do cloudu** u velké složky ji přesune z disku serveru do `<cloud>/Aladin/…`
  a na jejím místě nechá odkaz, takže cesty dál fungují. **Vrátit** ji přinese
  zpátky.
- **Automaticky** — po prvním ručním přesunu jde zapnout noční přesun
  souborů nad 50 MB, na které 30 dní nikdo nesáhl (nejvýš 20 GB za noc).
  Skryté složky, Obsidian a projekty v gitu zůstávají vždy na serveru.

Připojuje rclone z brány, tokeny leží mimo domov prostoru. Podrobně
v [gateway/README.md](gateway/README.md#cloud-prostoru-google-disk-onedrive).

## Playwright MCP (volitelné)

Prohlížeč pro Claude Code — otevře stránku, klikne, přečte konzoli, udělá screenshot.
Pracuje nad accessibility tree, ne nad pixely, takže nepotřebuje vision model.
Instalátor ho nabídne na konci, ručně to jsou dva příkazy:

```bash
claude mcp add playwright -s user -- npx @playwright/mcp@latest \
    --browser chromium --user-data-dir ~/.claude/browser-profile
npx @playwright/mcp@latest install-browser chrome-for-testing
```

- `-s user` = platí ve všech projektech; zapíše se do `~/.claude.json`, ne do repa.
- `--browser chromium` jede na bundlovaném Chromiu — výchozí kanál `chrome` by chtěl
  systémový Google Chrome.
- **`--user-data-dir` je to, díky čemu přihlášení vydrží.** Bez něj si Playwright MCP
  odvozuje profil z pracovní složky (`mcp-<kanál>-<hash cwd>` v cache), takže každý
  projekt v Hubu dostane vlastní prohlížeč — přihlásíš se do Googlu, přepneš tab
  a jsi zase odhlášený. Připnutý profil je jeden pro všechny projekty.
- Druhý příkaz je nutný: verze prohlížeče se váže na verzi MCP serveru, jinak první
  `browser_navigate` vrátí „Browser chrome-for-testing is not installed". Stahuje
  ~115 MB do `~/.cache/ms-playwright` (jen co chybí).
- Nástroje se pak jmenují `mcp__playwright__*` a naběhnou po restartu session.
- Bez vyskakujícího okna: přidat za `--browser chromium` ještě `--headless`.
- Snapshoty stránek si server ukládá do `.playwright-mcp/` v aktuální složce —
  hodí se do `.gitignore`.

### Profil prohlížeče

`~/.claude/browser-profile` je obyčejný profil Chromia: cookies, přihlášení, uložená
hesla. Záměrně **není v cache** — úklid disku by tichým smazáním odhlásil všechno.

```bash
python3 ~/.claude/tools/playwright_profile.py --path            # kde profil je
python3 ~/.claude/tools/playwright_profile.py --prune           # zahodit staré profily
```

Instalačka profil založí sama a přihlášení do něj **převezme** z toho nejpoužívanějšího
ze starých profilů po jednotlivých složkách (pozná ho podle přihlášeného účtu Google),
takže se nikdo nemusí přihlašovat znovu. Když nad starým profilem zrovna běží prohlížeč,
řekne to a nechá ho být — zavři ho a dožeň přenos jedním příkazem:

```bash
python3 ~/.claude/tools/playwright_profile.py            # přenese přihlášení
```

Přeskočí to, jakmile v novém profilu nějaký účet Google je; nepřihlášený profil
předtím odloží stranou (`browser-profile.backup-<datum>`), nikdy nemaže.
`--prune` zahodí staré profily po složkách; klidně to jsou stovky MB.

Daň za společný profil: **jeden profil = jeden běžící prohlížeč.** Když si o něj řeknou
dva taby naráz, druhý dostane „Browser is already in use for …" — buď zavřít ten první
(`browser_close`), nebo tomu druhému přidat `--isolated`.

Stav registrace ukáže `python3 ~/.claude/claude-hub.py --doctor` na řádku
`prohlížeč (MCP)`.

Odebrání: `claude mcp remove playwright -s user`.
[Dokumentace](https://playwright.dev/docs/getting-started-mcp)

## Gemini (Google AI Pro) přes Antigravity

Kdo má k Claudeovi i **Google AI Pro**, má dva oddělené týdenní limity. Srovnání
na 17 skutečných úlohách z tiskárny (Tomáš, 25. 10. 2026) vyšlo takhle:

- kancelářská práce (e-maily, tabulky, dokumenty) — **nastejno**,
- **obrázky** — Gemini udělá fotorealistický mockup trička za 50 s, Claude ho
  umí jen nakreslit kódem (canvas) za 5,6 min a vypadá podle toho,
- **hlasovky a videa** — Gemini je přepíše a popíše sám, Claude zvuk ani video nevnímá,
- Claude je **rychlejší** (10 s proti 16–24 s) a **lepší v překladu**,
- a hlavně: Claude měl týdenní limit ze 82 % pryč, Gemini skoro celý volný.

Aladin proto umí Gemini dvakrát:

1. **Jako agent v tabu** — „Gemini" v nabídce *Otevřít v…* a v **Nastavení →
   AI modely** (vývojářský režim). Běží v něm Antigravity CLI (`agy`) nad
   projektem, model jde vybrat v bublině (nabídka z `agy models`, otevře nový tab).
2. **Jako pomocník Clauda** — MCP server `gemini` (`tools/gemini_mcp.py`), který
   hub napojí sám, jakmile je `agy` nainstalovaný a aspoň jednou spuštěný.
   Claude pak má nástroje:

| Nástroj | Co dělá |
|---|---|
| `mcp__gemini__obrazek` | fotorealistický obrázek podle popisu (a předloh — logo, produkt), uloží PNG/JPG do projektu |
| `mcp__gemini__prepis` | nahrávka nebo hlasová zpráva (mp3, m4a, ogg/opus, wav…) → text, volitelně s časy |
| `mcp__gemini__video` | popis videa: co je vidět, texty na obrazovce a přepis řeči s časy |
| `mcp__gemini__zeptat` | obecné zadání s přílohami (PDF, fotky, tabulky), model `flash`/`carbon`, web ano/ne |

V pokynech serveru má Claude napsané, kdy Gemini použít: obrázky, zvuk, video
a hromadná rutina (hlavně když je jeho týdenní limit vysoko) ano; překlady,
texty a rychlé krátké odpovědi si nechá. Vypnout to jde v kartě **Gemini ·
Google AI Pro** (Nastavení → AI modely, je tam i bez vývojářského režimu):
*Claude si smí volat Gemini*. Napojení je pak vidět i v **Napojení → Součást appky**.

Totéž jde z terminálu (a ze skillů) příkazem `gemini-pomoc` — hub na něj dá
odkaz do `~/.local/bin` (Linux a macOS):

```bash
gemini-pomoc "Přepiš tuhle hlasovku" zprava.ogg
gemini-pomoc --ukol obrazek "Bílé tričko s logem na ramínku, studiové světlo" logo.png
gemini-pomoc --carbon "Vypiš z faktury položky a ceny jako tabulku" faktura.pdf
gemini-pomoc --web "Jaké formáty plakátů nabízí konkurence?"
gemini-pomoc --stav          # je nainstalovaný a přihlášený?
```

### Instalace a přihlášení

V kartě **Gemini · Google AI Pro** je *Nainstalovat* a pak *Přihlásit* — obojí
běží v tabu, ať je vidět, co se děje. Ručně:

```bash
curl -fsSL https://antigravity.google/cli/install.sh | bash      # Linux, macOS → ~/.local/bin/agy
irm https://antigravity.google/cli/install.ps1 | iex             # Windows (PowerShell) → %LOCALAPPDATA%\agy\bin
agy                                                              # přihlášení Google účtem (ten s AI Pro)
```

Přihlášení otevře prohlížeč; na stroji bez něj (prostor na serveru) `agy` vypíše
odkaz — otevřeš ho na svém zařízení, přihlásíš se a kód vložíš zpátky do tabu.
Na počítači si `agy` přihlášení drží v klíčence systému, na serveru v
`~/.gemini/antigravity-cli/`. Aktualizuje se sám (ručně `agy update`).

**Na serveru** se `agy` instaluje každému do jeho prostoru (`~/.local/bin`
v domově prostoru, ten je zapisovatelný a hub ho přidává do PATH tabů) —
každý se přihlašuje vlastním Google účtem a jede na vlastním limitu, takže
brána ho systémově neinstaluje.

Starší **Gemini CLI** (`npm @google/gemini-cli`) zůstává v katalogu jako
„Gemini CLI (klíč z AI Studia)" — osobní Google účty od 18. 6. 2026 neobsluhuje,
jede jen s klíčem `GEMINI_API_KEY`.

### Jak pomocník volá Gemini

`agy -p "…" --output-format json --sandbox --print-timeout …` v pevné pracovní
složce `~/.cache/aladin-gemini` (agy si každou novou složku zapisuje mezi
důvěryhodné — s dočasnou by ten seznam rostl). Přílohy jdou do podsložky pro
jedno volání (pevný odkaz, jinak kopie), takže Gemini nevidí nic jiného z disku,
a po volání se smažou. Vytvořené obrázky se seberou z té podsložky
i z `~/.gemini/antigravity-cli/brain/<konverzace>/` a zkopírují do projektu.

- **Modely:** `flash` je výchozí (rychlý, velký limit), `carbon` silnější — na
  faktury, inventury a rozměry (Flash jednou spletl velikosti). Id se berou
  z `agy models` a drží den v `~/.claude/hub-gemini.json`.
- **Limity Google AI Pro (týdně):** Flash ~5 000 krátkých dotazů, ~2 000 s PDF
  nebo fotkou; Carbon má limit menší. Kolik zbývá, ukáže `/usage` v tabu s Gemini; karta
  v Nastavení ukazuje, kolikrát šlo volání přes Aladina tento týden.
- **Strop na vstup:** 20 souborů, 300 MB na soubor, 600 MB dohromady. Čas:
  5 min dotaz, 10 min obrázek a přepis, 15 min video.
- **Web** jen na výslovné svolení (`web: true` / `--web`) — jinak Gemini odpoví „NEVÍM".
- Do `~/.gemini/antigravity-cli/settings.json` (píše do něj i agy sám) se jen
  doplní `toolPermission: proceed-in-sandbox`, když tam ten klíč ještě není.
  Bez něj se v neinteraktivním běhu nesmí ani grep a delší soubor se zasekne.
- Chyby jsou česky a s cestou, co dělat: nepřihlášený → Nastavení → AI modely →
  Gemini → Přihlásit; vyčerpaný limit → zkus Flash nebo to udělej sám.

## Napojení na cizí služby (MCP)

**Nastavení → Napojení** ukáže všechno, na co Claude Code dosáhne, a u každého
jestli to opravdu odpovídá:

- **konektory z účtu** (`claude.ai …`) — ty na disku v žádném souboru nejsou,
  ví o nich jen Claude Code sám,
- **servery ze stroje** — `~/.claude.json`, user scope, platí ve všech projektech,
- **servery z projektu** — `.mcp.json` ve složce projektu; platí jen tam, tak
  jsou v seznamu označené.

Zdrojem pravdy je `claude mcp list`, který každý server rovnou osloví — proto to
pár sekund trvá a proto se pozná i registrace, která sice existuje, ale vypršelo
jí přihlášení. Totéž vypíše i `--doctor`:

```bash
python3 ~/.claude/claude-hub.py --doctor
#   napojení (MCP)       9 z 13 připojeno, 4x chce přihlásit
#                        + figma — připojeno
#                        ! claude.ai Gmail — chce přihlásit
```

### Vlastní napojení

Jako *Add custom connector* v oficiální appce Claude: v Propojených službách
je poslední karta **Vlastní napojení** → *+ Přidat napojení*, vyplní se
**název** a **adresa vzdáleného MCP serveru** (https, `…/sse` jede přes SSE).
V **Pokročilých nastaveních** jde zadat OAuth Client ID a Secret — jen pro
služby, které si klienta neumí zaregistrovat samy; u nich se jako redirect URI
zapíše `http://localhost:33418/callback`.

Hub server zaregistruje (`claude mcp add -s user <název> <adresa>`) a zeptá se
ho, co chce: když přihlášení nepotřebuje, je hotovo hned, jinak se přihlašuje
stejně jako u Freela. Secret jde do Claude Code jen proměnnou prostředí, ne na
příkazový řádek ani do `~/.claude.json`. Nefunkční adresa se nezaregistruje.
V kartě jsou i vzdálené servery přidané dřív ručně (`figma`…), na serveru jdou
nasdílet dalším lidem jako ostatní účty.

### Katalog napojení

Napojení se nemusí skládat ručně přes `claude mcp add`. V **Nastavení → Napojení**
je pod seznamem katalog: klikneš na *Napojit*, vyplníš (když je co) a hotovo.

| | Co to je | Čím jede |
|---|---|---|
| **Google Workspace** | Gmail, Disk, Dokumenty, Tabulky, Kalendář, Slides, Formuláře, Úkoly, Kontakty, Apps Script — čtení i zápis do buněk | `uvx workspace-mcp`, [MIT](https://github.com/taylorwilsdon/google_workspace_mcp) |
| **Google Tabulky** | jen tabulky, zato i vzorce zvlášť od hodnot | `uvx mcp-google-sheets`, [MIT](https://github.com/xing5/mcp-google-sheets) |
| **Context7** | aktuální dokumentace knihoven místo hádání z paměti modelu | https, [MIT](https://github.com/upstash/context7) |
| **Fetch** | stáhne stránku a převede ji na text | `uvx mcp-server-fetch`, MIT |
| **Souborový systém** | čtení a zápis ve vybrané složce | `npx @modelcontextprotocol/server-filesystem`, MIT |
| **Paměť** | strojový graf entit a vztahů | `npx @modelcontextprotocol/server-memory`, MIT |
| **Sekvenční uvažování** | rozloží úlohu na kroky, ke kterým se dá vracet | `npx @modelcontextprotocol/server-sequential-thinking`, MIT |
| **Clockify** | výkazy času a stopky | https + API klíč |

U každé položky je vidět, odkud je a pod jakou licencí — cizí kód, který se bude
spouštět, to má mít napsané dřív, než se na něj klikne. Nic se neinstaluje
dopředu: `uvx` i `npx` si balíček stáhnou při prvním spuštění.

**Návod je uvnitř.** Co se neobejde bez přípravy jinde, má v kartě očíslované
kroky a u každého tlačítko, které otevře přesně tu stránku, o které krok mluví —
u Google Workspace se tím naklikáním projde od založení projektu přes zapnutí
všech deseti API jedním odkazem až po klienta OAuth. Odškrtnuté kroky zůstanou
odškrtnuté i po zavření okna, takže se dá kdykoli přestat a vrátit se k tomu.
Pod kroky je rovnou pole na údaje, takže se nikam nepřepisuje.

**Kde má platit** je součást formuláře:

- *Všude (globálně)* — zapíše se do `~/.claude.json` (user scope) a platí ve všech projektech.
- *Jen v jedné složce* — vznikne `.mcp.json` v projektu. Ten se veze s repem, takže stejné napojení má i další člověk v týmu.

Údaje, na které se katalog ptá (API klíče, OAuth secret), jdou rovnou do
`claude mcp add`. Hub si je nikam neukládá a do logu se nedostanou.

### Clockify

Výkazy času, projekty a spuštěné stopky přímo z Claude Code. V nastavení stačí
vložit API klíč (Clockify → foto profilu → Preferences → Advanced → Manage API
keys → Generate New), ručně to je jeden příkaz:

```bash
claude mcp add clockify https://api.clockify.me/mcp-server/mcp \
    -s user --transport http --header "x-api-key: <klíč>"
```

Klíč si zapíše Claude Code do `~/.claude.json` — hub ho nikam neukládá a do logu
se nedostane. Instalačka ho vezme i z proměnné `CLOCKIFY_API_KEY`, takže projde
i běh s `--yes`.

#### Stopky v panelu (Start/Stop)

V panelu vpravo je pod rychlými akcemi sekce **STOPKY**: vybereš projekt, dáš
**Start** a u tabu běží čas. Po **Stopu** je záznam rovnou v Clockify.

Jede to **mimo agenta** — rychlé akce vedle jsou slash příkazy, které píše Claude
do terminálu, tohle je obyčejné tlačítko na backend. Nic se neposílá do modelu,
takže čas jde měřit i v tabu, kde zrovna nic neběží.

- Projekt se u složky vybere **jednou** a hub si ho pamatuje (`clockify_map`
  v `hub-config.json`), podruhé stačí Start.
- Přihlašovací údaje se berou z `~/.claude/clockify/config.json` — ze **stejného**
  souboru, jaký používá automat `~/.claude/hooks/clockify-log.py`. Když soubor
  chybí, sekce se vůbec neukáže.
- Popis („na čem děláš") je nepovinný a záznam pověsí pod úkol z `taskName`,
  takže ruční i automatické měření končí na stejném místě.
- Clockify dovolí jen jedny běžící stopky: Start u druhého projektu ty první
  sám zastaví.

## Přihlášení vlastním účtem

Aplikace **žádné přihlašovací údaje neobsahuje ani nesdílí** — každý si pustí Claude Code
pod svým účtem:

1. Otevři v Hubu libovolný projekt (nebo tab **shell** a napiš `claude`).
2. V Claude Code napiš `/login` a projdi přihlášením v prohlížeči.
3. Token se uloží do `~/.claude/.credentials.json` na tvém počítači — do repa nepatří
   a je v `.gitignore`.

## Záloha paměti

Vault je obyčejná složka s markdownem, takže „napojení na cloud" znamená jedinou
věc: ať leží uvnitř složky, kterou už něco synchronizuje. Nastavení nabídne, co
na stroji najde:

| Volba | Kdy dává smysl |
|---|---|
| **privátní repo na GitHubu** | funguje bez doinstalování čehokoli, a na Linuxu je to jediná spolehlivá cesta — OneDrive tam oficiálního klienta nemá; po každém sezení se změny pošlou samy |
| **složka v cloudu** | OneDrive, Dropbox, Nextcloud, pCloud, MEGA, Syncthing, iCloud — co je na disku, to se nabídne |
| **vlastní složka** | když máš sync jinde |

Přesun opravuje i symlink `~/.claude/projects/<…>/memory`; bez toho by paměť
po přesunu oslepla.

## Aktualizace

**Aktualizovat a načíst znovu nejsou totéž.** ⟳ v hlavičce jen přečte projekty
a paměť. Aktualizace mění samotnou aplikaci a bydlí v ⚙ → *Aktualizace aplikace*:
zjistí, jestli je na GitHubu novější vydání, a když ano, stáhne ho a přeinstaluje.

Verze se čte **ze souboru nainstalované kopie**, ne z modulu v paměti — jinak
by aplikace po aktualizaci hlásila pořád tu starou. Porovnává se s poslední
značkou v repu po složkách, ne jako text, takže `1.10.0` je novější než `1.9.0`.
Samotná aktualizace běží na serveru na pozadí a stránka se na stav ptá, takže
ji přežije i reload okna. Aktualizace
funguje i bez klonu: zdroj si stáhne do `~/.claude/hub-src`.

### Restart po aktualizaci — taby zůstanou

Nová verze se projeví až po startu, tak se hub **restartuje sám** a otevřené
taby vrátí zpátky. Nic se nepotvrzuje a nikam se neklika.

Jak to jde za sebou:

1. Před vypnutím se zapíše, co je otevřené, do `~/.claude/hub-restore.json` —
   u tabů s Claudem i **id konverzace**, takže se dá navázat.
2. Pustí se nová instance a stará skončí. (Ne `execv`: okno na Linuxu běží
   uvnitř procesu a jeho smyčka se z obsluhy požadavku ukončit nedá.)
3. Nové okno si stav jednou přečte, soubor zahodí a taby otevře —
   u Clauda přes `claude --resume`, takže konverzace **pokračuje tam, kde byla**.

**Co restart nepřežije:** běžící program v terminálu. Pseudoterminál patří
procesu, který umírá s ním, takže se neobnovuje „co zrovna běželo", ale
konverzace. Rozepsaný text v bublině je taky pryč — hub ho před restartem
neukládá, tak si ho radši odešli.

Uložený stav platí **hodinu**. Kdyby se hub nepustil, taby z minula už by po
takové době jen mátly, tak se zahodí.

Z příkazové řádky je to pořád ten samý jeden řádek:

```bash
curl -fsSL https://raw.githubusercontent.com/IT-Brno/aladin/main/get.sh | bash
```

## Konfigurace

`~/.claude/hub-config.json` (vzor je [`hub-config.example.json`](hub-config.example.json)):

| Klíč | Význam | Výchozí |
|---|---|---|
| `project_dirs` | složky, ve kterých se hledají projekty (neexistující se ignorují) | `~/Desktop`, `~/Projects`, `~/dev`, `/opt/lampp/htdocs` |
| `brain_dir` | Obsidian vault s pamětí; když neexistuje, sekce paměti se skryje | `~/Obsidian/Claude-Brain` |
| `icon` | ikona okna | `~/.local/share/icons/claude-code.png` |
| `ftp_deploy_script` | skript pro FTP deploy (není součástí repa) | `~/.claude/ftp-deploy.sh` |
| `bash` | cesta k `bash.exe` (Windows); prázdné = najde se sám | `""` |
| `browser` | čím otevřít okno; prázdné = chromium → WebKitGTK → výchozí prohlížeč | `""` |
| `remote_enabled` | přístup z telefonu přes Tailscale (přepíná se v nastavení) | `false` |
| `remote_port` | port, na kterém poslouchá listener pro telefon | `8760` |
| `remote_token` | dlouhodobý token spárovaného telefonu (vyrobí se sám) | `""` |
| `remote_keep_running` | nechat hub běžet i po zavření okna, ať je telefon dostupný pořád | `false` |
| `server_mode` | otevírat appku rovnou v prostoru na serveru (zapne se, když okno na server přejde) | `false` |
| `gw_server` | adresa serveru s bránou | `""` |
| `gw_token` | token zařízení z přihlášení na server — heslo se neukládá | `""` |
| `gw_user` | kdo je na serveru přihlášený (jméno, e-mail; předvyplní přihlášení) | `null` |
| `memory_autosave` | paměť se ukládá sama (přepíná se v ⚙ → Paměť) | `true` |
| `memory_autosave_idle` | po kolika minutách ticha se session uloží | `20` |
| `memory_autosave_model` | model pro ukládání na pozadí | `sonnet` |
| `uspat_taby_min` | po kolika minutách klidu se tab s Claudem uspí (proces skončí, otevřením nebo zprávou se vrátí `--resume` do téže konverzace); nepracující tab bez úloh na pozadí, ne ten, na který se člověk dívá; u prostoru nad 70 % stropu paměti už po 2 min; `0` = vypnuto. Jde i přes `HUB_USPAT_TABY_MIN` | `5` na serveru, `15` na počítači |
| `verxee_debug_klic` | tlačítka Chyba / Návrh v horní liště: zakládají tickety v Pendulu, v projektu Aladin. Veřejný klíč `ptk_…` z Pendula → projekt → Tickety → Nasazení na web, mezi doménami `127.0.0.1` a `localhost` (na serveru adresa brány, klíč tam nastaví `claude-hub-admin verxee set`). Hlásí se jménem a e-mailem účtu na serveru, na počítači bez něj účtu claude.ai. Vlastní klíč `vxd_…` hlásí do [Verxee Debug](https://alba-rosa.cz/debug/). Prázdný řetězec tlačítka vypne. Přepíná se v ⚙ → Ostatní | klíč projektu Aladin |

Projekt se do panelu dostane, když ve složce je `.git`, `package.json`, `composer.json`,
soubor `*.php` nebo Shopify struktura (`sections/`, `templates/`) — podle toho se pozná
i typ (Git / Node / PHP / Shopify).

## Obsah repa

```
packaging/                instalačky ke stažení: launcher.py (spouštěč v balíku), stage.py
                          (přenosný Python + zdroj), linux/ (AppImage), windows/ (Inno Setup), mac/ (.dmg)
hub/setup.py              instalace v okně: install.sh --app / install.ps1 -App s průběhem pro stránku
hub/static/setup.js       obrazovka instalace při prvním spuštění staženého balíku
.github/workflows/instalacky.yml  sestavení instalaček ke každé značce v* a přidání k vydání
get.sh                    jednořádková instalace (curl … | bash) — stáhne repo a spustí install.sh
get.ps1                   totéž pro Windows (irm … | iex)
install.sh                instalačka pro Linux/macOS
make-zip.sh               balíček k rozeslání (ZIP + návod pro příjemce, bez gitu a GitHubu)
install.ps1               instalačka pro Windows (winget, zástupci, pywinpty)
claude-hub.py             launcher — nastartuje server a otevře okno (--doctor, --no-browser)
hub/core.py               konfig, skenování projektů a paměti, platformové rozdíly
hub/server.py             lokální HTTP + websocket server, správa pty session
hub/pty_backend.py        pty: stdlib na Linux/macOS, pywinpty na Windows
hub/window.py             hostitel okna: chromium --app → WebKitGTK → prohlížeč
hub/static/               UI (index.html, hub.css, hub.js) + přibalený xterm.js
claude-wrapper.sh         boot sekvence před spuštěním claude + restart po ctrl+c
hub/static/ime.js         vstup s diakritikou — composition events místo xterm.js
hub/static/clipboard.js   schránka přes server (WebKitGTK stránku k ní nepustí)
hub/static/onboarding.js  průvodce prvním spuštěním
hub/static/settings.js    nastavení po sekcích (vzhled, projekty, paměť, napojení, aktualizace, logy)
hub/static/composer.js    bublina místo vstupního řádku (text, model, slash příkazy, přílohy, režimy)
                          + karta s dotazem, když se Claude Code ptá
hub/static/stats.js       statistiky používání
hub/account.py            účet na serveru: ověření adresy, přihlášení, předání okna bráně
hub/static/server.js      přihlášení na server, přechod okna do prostoru a zpět, obrazovka při startu
hub/pocitac.py            Claude ze serveru na počítači: most k bráně a provádění úkolů (soubory, příkazy)
hub/predplatne.py         Claude v prostoru na vlastním předplatném: claude setup-token → brána; příprava Claude Code v prostoru
hub/static/predplatne.js  karta s propojením předplatného, stránka Nastavení → Předplatné
hub/static/predplatne-sprava.js  její část pro administrátora: co platí server, kdo na čem jede, brzda
hub/ucet_claude.py        e-mail účtu Claude k předplatnému (podle organizace z hlavičky odpovědi)
gateway/safefs.py         zápis brány do domovů bez následování odkazů (O_NOFOLLOW, dir_fd)
hub/static/pocitac.js     volba přístupu, dotaz před prvním vstupem do prostoru, štítek počítače v prostoru
tools/pocitac_mcp.py      MCP server v prostoru — nástroje mcp__pocitac__* pro Claude Code (i úkoly na později)
hub/gemini.py             Gemini (Google AI Pro) jako pomocník Clauda: stav, napojení MCP, příkaz gemini-pomoc
tools/gemini_mcp.py       MCP server — nástroje mcp__gemini__* (obrázek, přepis, video, zeptat)
tools/gemini_pomoc.py     jak se volá agy (Antigravity CLI) + příkaz gemini-pomoc v terminálu
hub/restart.py            restart po aktualizaci: uloží otevřené taby (i id konverzací) a vrátí je
hub/clockify.py           stopky u projektu: Start/Stop rovnou do Clockify, mimo agenta
hub/static/clockify.js    panel stopek v rychlých akcích — výběr projektu, běžící čas
hub/remote.py             přístup z telefonu: stav Tailscalu, `tailscale serve`, párovací adresa
hub/qr.py                 QR kód jako SVG, jen ze standardní knihovny (bez závislostí)
hub/static/mobile.js      chování na telefonu: šuplík, dlouhý stisk, klávesnice, service worker
hub/static/manifest.webmanifest  aby se hub dal nainstalovat na plochu jako aplikace
hub/static/sw.js          service worker — nekešuje; slušná hláška, když server nejede, a příjem sdílení
hub/static/sdileni-okno.js okno „Sdílet chat“: lidé, odkaz s heslem, k čemu se ostatní dostanou
hub/sdileni.py            pravidla sdíleného chatu; hlídá je tools/sdileni_hook.py před každým nástrojem
hub/static/sdileni.js     sdílení z jiných appek v telefonu: „Kam to poslat?" a vložení do bubliny chatu
mobile/android/           obal pro Android (.apk): WebView + čtečka QR
.github/workflows/android.yml  sestavení APK v GitHub Actions
hub/stats.py              počítání statistik z ~/.claude (přírůstkově, s mezipamětí)
hooks/save-session.py     Stop hook — uloží stav projektů do session-state.md
hooks/session-start.py    SessionStart hook — pravidla uživatele z paměti (i po zkrácení konverzace), kategorie skillů, stav minulé session
hooks/memory-autosave.py  Stop + SessionEnd hook — paměť a poznámka k projektu se ukládají samy
tools/settings_merge.py   přidá hooky (a volitelně bypass) do settings.json, se zálohou
tools/windows-check.ps1   kontrola na Windows: odkazy, ConPTY, schránka, složka paměti
tools/make-icons.py       ze značky vyrobí .png, .ico i favicony (jediná cesta, jak vznikají)
tools/uitest.mjs          zkouška UI na všech jádrech a velikostech (Chromium, Firefox, WebKit)
gateway/                  víceuživatelská brána — účty, izolace, prostor každého uživatele
skills/<jméno>/SKILL.md   šablony slash příkazů ({{MEMORY_DIR}} apod. doplní instalátor)
legacy/claude-hub-gtk.py  původní GTK 3 + VTE verze (Linux only, už se neinstaluje)
hub-config.example.json   vzor konfigurace
settings.example.json     vzor zapojení hooků (bez jakýchkoli klíčů)
assets/claude-code.png    ikona Aladina (černý džin na bílém) — zdroj všech ikon (tools/make-icons.py)
assets/aladin-dzin.svg    džin jako vektor (lišta, načítání, okna — v barvě prostředí)
assets/hub-mark.svg       značka pro README a dokumentaci (džin na bílé dlaždici)
assets/hub-wordmark.svg   logo se jménem (řídí se motivem čtenáře)
assets/claude-code.ico    ikona zástupců na Windows (16–64 px jako BMP, 128/256 jako PNG)
hub/static/favicon.ico    ikona okna na Windows — bere se z favicony, ne ze zástupce
assets/vault/MEMORY.md    rozcestník paměti pro nově založený vault
```

## Zkouška klientů

Hub je jedno UI na pěti systémech, takže se nejlíp rozbije tam, kde zrovna
nekoukáš. `tools/uitest.mjs` ho projde na všech jádrech prohlížečů a
velikostech, na kterých má běžet, a ověří přesně to, co se v praxi rozbíjelo:
že se **načte pole na psaní**, že jde **přepnout model**, že se otevřou
slash příkazy a nastavení — a že se **v klidu nic nepřepočítává**.

```bash
python3 claude-hub.py --no-browser        # v jednom okně, vypíše URL
node tools/uitest.mjs <url>               # v druhém; nebo jen: … <url> ios mac
```

| profil | jádro | co zastupuje |
|---|---|---|
| `windows` | Chromium 1536×824 @1,25 | notebook s Windows ve výchozím škálování |
| `linux` | Chromium 1920×1000 | běžný desktop |
| `firefox` | Firefox 1600×900 | jiné jádro, jiné chyby |
| `mac` | **WebKit** 1440×860 @2 | Safari na Macu (stejný engine) |
| `android` | Chromium, Pixel 7, dotyk | telefon |
| `ios` | **WebKit**, iPhone 13, dotyk | Safari na iPhonu (stejný engine) |

Mac a iOS nejsou napodobenina: WebKit v Playwrightu je engine Safari, takže
chyby v CSS a v JS to najde stejně jako cílový stroj.

**Co to nepokrývá** a musí se zkusit ručně: ConPTY na Windows, instalačky,
chování nativních aplikací a cokoli, co dělá operační systém pod prohlížečem.

## Když něco nehraje

⚙ → **Logy**: co se v aplikaci dělo — starty, otevřené taby, běhy na pozadí,
chyby ze serveru i ze stránky (obojí končí ve stejném souboru, aby se problém
nehledal na dvou místech). Tlačítko **Zkopírovat hlášení** dá do schránky
prostředí i posledních 300 řádků logu; **Uložit hlášení** z toho udělá soubor.
Aplikace nikam nic sama neposílá.

Soubor leží v `~/.claude/hub.log` a po megabajtu se odloží stranou
(`hub.log.1`), takže neroste donekonečna.

## Bezpečnost

Hub umí spouštět shell, takže stojí za to vědět, čím je to ohraničené: server
poslouchá jen na `127.0.0.1`, na náhodném portu a na token. Přístup z telefonu
přidává druhý listener — ten je vypnutý, dokud si ho nezapneš, poslouchá jen
uvnitř tailnetu (nikdy na `0.0.0.0`), má vlastní dlouhodobý token, který jde
kdykoli vyměnit tlačítkem „Odpojit telefon", a odmítne požadavek s cizím
`Origin`. Co revize našla a co
se s tím udělalo — hlavně spuštění cizího příkazu přes jméno složky — je
v [SECURITY.md](SECURITY.md).

## Co v repu záměrně není

Osobní věci ze `~/.claude`: `settings.json` s tokeny, `.credentials.json`, obsah paměti
(Obsidian vault), `.ftp-deploy.json` s FTP hesly a skript `ftp-deploy.sh`. Repo je
privátní, ale i tak sem tajemství nepatří.

## Aktualizace

```bash
cd claude-code-hub && git pull && bash install.sh          # Linux / macOS
```
```powershell
cd claude-code-hub; git pull; powershell -ExecutionPolicy Bypass -File install.ps1
```

`hub-config.json` zůstane nedotčený, přepíší se soubory aplikace a znovu vyrenderují
slash příkazy z repa. Vlastní příkazy ve `~/.claude/skills/` zůstanou.
