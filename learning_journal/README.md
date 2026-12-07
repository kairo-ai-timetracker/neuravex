# Leerdagboek van de bot

Alles wat de bot leert, bewaard buiten de server: één bestand per maand
(`YYYY-MM.md`). De dagelijkse controle (geplande taak "neuravex-daily-check")
vult het elke dag aan met de `LEARNED`-regels van de nacht en de laatste
`STATUS` per portfolio uit de Railway-logs, en commit het naar git.

Waarom: de Railway-logs worden na enkele dagen gewist. In de database
(`learning_events`, `learned_settings`) blijft alles ook staan, en niets in de
code verwijdert die rijen (ook een simulatie-reset niet). Dit dagboek is de
tweede kopie, leesbaar zonder server en zonder login.

Nooit regels uit dit dagboek verwijderen of herschrijven; alleen aanvullen.
