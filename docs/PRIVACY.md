# Data handling

- The uploaded file stays in browser memory and is sent over the network only when an analysis or report runs. Refreshing the page discards it.
- The API processes it in memory. The web framework may spool a large upload to a temporary file that is deleted when the request ends. The application itself writes nothing to disk and has no database.
- Responses are marked `no-store`.
- No data goes to external AI services. There are no trackers or cookies.
- Application logs record only the type of unexpected errors. The hosting provider keeps its own request logs (time, address, path).
- File type, size, row count and structure are validated. Control characters are stripped from text.
- Text that could run as a spreadsheet formula is neutralised on export. Report text is escaped.

The demo has no sign-in or rate limiting. No SOC 2, GDPR or other compliance is claimed. Remove personal data before uploading.
