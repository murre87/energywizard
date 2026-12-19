- **Pengar: ingen krona räknas två gånger**

- EV-skuggsimuleringen i månadsrapporten räknar tidstariffen en gång
  (råa spotpriser, inte redan tidstariff-pålagda rader).
- Grid Rewards automatiska bokföring drar av bilens tajmningsnytta för
  samma flytt, så styrning och ersättning aldrig dubbelräknas.
- Samma Tibber-sensor kan inte bokföras för både bil och batteri;
  den andra enheten stoppas med en ärlig varning.
- Nätnyttan räknas en gång i solåterbetalningen, oavsett om den är
  satt i prisinställningarna, solinställningarna eller båda.
- 14-dygnsbeslutet i skuggläge räknar på skuggperioden (inte hela
  historiken) och visar månadstakt först från 30 räknade skuggdygn;
  dessförinnan "samlar data" med dygnsantal.
- Partiella dygn väger sin täckning i månadstakten, elstöd med för
  lite mätning blir väntande i stället för underskattat, undviken
  minusprisexport värderas mot verklig säljintäkt, HA-prissensor i
  fel valuta sparas inte, månadsrapport-PDF:en klipper inget och
  totalen heter total nytta överallt.
