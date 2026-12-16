# Storage

Runtime file storage used by the backend.
- `attachments/` ? chat attachments uploaded via `/attachments/upload` (not auto-ingested into the shared knowledge base).
- Original document uploads are stored in the configured `UPLOAD_DIR` (`./uploads` by default).
