# Leerdagboek van de bot

Alles wat de bot leert, bewaard buiten de server: één bestand per maand
(`YYYY-MM.md`). Sinds 23 december 2026 schrijft de server dit zelf: na de
nachtelijke leerronde zet hij wat hij leerde en de stand per portfolio hier
(backend/app/core/journal.py, met NEURAVEX_JOURNAL_TOKEN op Railway). Om 09:30
vult een cloudtaak op claude.ai ("Neuravex: dagelijkse controle (cloud)") het
aan met een korte analyse en de testuitslag. Geen van beide heeft de laptop
nodig. De laptop haalt bij elke aanmelding een kopie op (scripts/backup_neuravex.ps1:
git pull plus een export van alle leergegevens naar ..\backups).

Waarom: de Railway-logs worden na enkele dagen gewist. In de database
(`learning_events`, `learned_settings`) blijft alles ook staan, en niets in de
code verwijdert die rijen (ook een simulatie-reset niet). Dit dagboek is de
tweede kopie, leesbaar zonder server en zonder login.

Nooit regels uit dit dagboek verwijderen of herschrijven; alleen aanvullen.
