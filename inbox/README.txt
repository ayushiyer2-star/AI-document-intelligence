Watched-folder inbox for DocIntel.

Create a "Watched folder" connector in Integrations → Connectors with a path such as "scanner".
Files dropped into inbox/scanner/ are ingested automatically (every 5 minutes, or with "Run now")
and then moved to inbox/scanner/processed/.
