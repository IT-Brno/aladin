# Jak nainstalovat Aladina

Návod pro každého, i bez znalosti příkazové řádky. Celé to zabere pár minut.
Všechno ke stažení na jednom místě: **https://aladin.brnenskaburzoazie.cz**.

## 1. Stáhni instalačku pro svůj systém

| Systém | Soubor |
|---|---|
| **Windows** 10/11 | [Aladin-windows-x64.exe](https://github.com/IT-Brno/aladin/releases/latest/download/Aladin-windows-x64.exe) |
| **Mac** s čipem M1–M4 | [Aladin-mac-arm64.dmg](https://github.com/IT-Brno/aladin/releases/latest/download/Aladin-mac-arm64.dmg) |
| **Mac** s procesorem Intel | [Aladin-mac-x64.dmg](https://github.com/IT-Brno/aladin/releases/latest/download/Aladin-mac-x64.dmg) |
| **Linux** | [Aladin-linux-x64.AppImage](https://github.com/IT-Brno/aladin/releases/latest/download/Aladin-linux-x64.AppImage) |
| **Android** | [Aladin-android.apk](https://github.com/IT-Brno/aladin/releases/latest/download/Aladin-android.apk) |

Nevíš, jaký máš Mac? Klikni vlevo nahoře na  → **O tomto Macu**. U řádku
*Čip* je „Apple M…“ (tedy Apple Silicon), u řádku *Procesor* je „Intel“.

## 2. Spusť ji

**Windows:** dvakrát klikni na `Aladin-windows-x64.exe`. Když se objeví modré okno
„Systém Windows ochránil váš počítač“, klikni na **Další informace** →
**Přesto spustit**. Instalačka nechce heslo správce.

**Mac:** otevři `.dmg` a přetáhni Aladina do složky **Aplikace**. Pak ho
spusť z Aplikací. Když Mac napíše, že aplikaci nejde ověřit, otevři
**Nastavení systému → Soukromí a zabezpečení** a dole klikni na **Přesto
otevřít** (stačí jednou).

**Linux:** na staženém souboru klikni pravým tlačítkem → **Vlastnosti** →
zaškrtni **Povolit spouštění jako program**. Pak na něj dvakrát klikni.

Instalačka nainstaluje jen samotnou aplikaci a za chvilku ji sama otevře.
Na nic se neptá.

## 3. Projdi průvodce v aplikaci

Aplikace tě provede pár kroky:

1. **Kde chceš pracovat:** *Na tomto počítači*, nebo *Na serveru*. Server
   vyber, když ti někdo dal adresu serveru a přihlašovací údaje. Na počítači
   pak nic dalšího instalovat nemusíš, rovnou se přihlásíš.
2. **Co chceš používat:** psaní s Claudem je vždycky, přidat můžeš práci
   s webem, poznámky a paměť nebo programování. Podle toho se nabídne jen to,
   co k tomu patří.
3. **Co počítač potřebuje:** seznam věcí, bez kterých Aladin nepojede, nebo
   které se hodí.
   - **✓ zelená:** je připravené.
   - **! červená, „potřeba“:** bez tohohle se chat s Claudem neotevře.
     Klikni na **Nainstalovat**.
   - **○ šedá, „volitelné“:** hodí se, ale není nutné. Můžeš nainstalovat
     teď, nebo kdykoli později.

   Instalace běží na pozadí a je vidět, jak dlouho trvá. Stahování může
   zabrat pár minut, okno nech otevřené.
4. **Propojení se službami:** Google, Freelo, Clockify… připoj, co používáš.
5. **Vzhled** (a podle výběru i projekty, poznámky a záloha).
6. **Hotovo.** Napiš Claudovi první zprávu. Při první zprávě se přihlásíš
   ke svému účtu Claude.

## Když se něco samo nenainstaluje

Některé věci se tlačítkem nainstalovat nedají. Chtějí třeba heslo
k počítači, nebo na počítači chybí nástroj, přes který se instaluje. U nich
klikni na **Ručně**. Ukáže se příkaz a tlačítko **Zkopírovat**.

**Windows:**
1. Klikni na **Zkopírovat**.
2. Klikni na **Start** (logo Windows), napiš **PowerShell** a otevři
   *Windows PowerShell*. Jako správce ho spouštět nemusíš.
3. Do okna klikni **pravým tlačítkem myši**. Tím se příkaz vloží. Stiskni
   **Enter**.
4. Počkej, až příkaz doběhne. Pak se vrať do Aladina a klikni na
   **Zkontrolovat znovu**.

**Mac:**
1. Klikni na **Zkopírovat**.
2. Stiskni **⌘ + mezerník**, napiš **Terminál** a stiskni Enter.
3. Vlož příkaz (**⌘ + V**) a stiskni **Enter**. Když se zeptá na heslo,
   napiš heslo k Macu. Při psaní ho neuvidíš, to je v pořádku. Pak Enter.
4. Až příkaz doběhne, vrať se do Aladina a klikni na **Zkontrolovat znovu**.

**Linux:**
1. Klikni na **Zkopírovat**.
2. Otevři Terminál (**Ctrl + Alt + T**).
3. Vlož příkaz (**Ctrl + Shift + V**) a stiskni **Enter**. Když se zeptá na
   heslo, napiš svoje heslo k počítači. Při psaní ho neuvidíš. Pak Enter.
4. Až příkaz doběhne, vrať se do Aladina a klikni na **Zkontrolovat znovu**.

Pod příkazem je i odkaz **Stáhni instalačku ze stránek výrobce**. Je to
druhá cesta: stáhneš běžný instalační program, nainstaluješ ho jako jakýkoli
jiný a pak klikneš na **Zkontrolovat znovu**.

## Později

Každý krok průvodce jde přeskočit (**Přeskočit krok**, nebo **Přeskočit vše**).
Seznam najdeš kdykoli v **Nastavení → Počítač**. Když na úvodní obrazovce
uvidíš hlášku, že něco chybí, klikni u ní na **Doinstalovat** a dostaneš se
na stejné místo.

Aktualizace Aladina se instalují samy (Nastavení → Aktualizace).
Instalačku znovu stahovat není potřeba.

## Co se instaluje a proč

| Co | Proč | Jak |
|---|---|---|
| **Claude Code** | samotný Claude, se kterým mluvíš (potřeba všude) | tlačítkem, bez hesla |
| **Git for Windows** | jen Windows: příkazová řádka, na které Claude běží (potřeba) | tlačítkem, přes winget. Windows se jednou zeptá na povolení |
| **Node.js** | prohlížeč pro Clauda a část napojení na služby | tlačítkem (Linux bez hesla, Mac přes Homebrew) |
| **Prohlížeč pro Clauda** | Claude si sám otevře web, klikne nebo udělá snímek (~190 MB) | tlačítkem, až je Claude Code a Node.js |
| **Obsidian** | poznámky s pamětí (vývojářský režim) | tlačítkem, nebo instalačka z obsidian.md |
| **GitHub CLI** | nahrávání projektů na GitHub (vývojářský režim) | tlačítkem na Windows/Macu, na Linuxu příkazem |
| **Schránka** | jen Linux: kopírování a vkládání v chatu | příkazem (chce heslo) |

Když si nevíš rady, pošli snímek obrazovky s krokem **Co počítač
potřebuje** tomu, kdo ti Aladina doporučil. Z něj je hned vidět, co chybí.
