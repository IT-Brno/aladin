---
name: nahravej
description: Nahraje obrazovku počítače do videa (jako Loom, jen lokálně). Použij, když uživatel řekne „nahrávej“, „nahraj obrazovku“, „natoč, co dělám“, „zastav nahrávání“.
---

```bash
cd ~/.claude && python3 -m hub.nahravani start   # spustí (obraz + mikrofon)
cd ~/.claude && python3 -m hub.nahravani stop    # zastaví, vypíše cestu k videu
cd ~/.claude && python3 -m hub.nahravani stav
```

Po zastavení dej do odpovědi úplnou cestu k videu. Video zůstává v počítači (`Videa/Aladin`), nikam ho neposílej ani nenahrávej, pokud o to uživatel výslovně nepožádá.
