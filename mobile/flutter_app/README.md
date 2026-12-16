# Flutter client — Smart University Quality Assistant

Unified, role-based mobile client for the FastAPI RAG backend in this
repository.

- **One login for everyone.** The user enters a university email, receives a
  one-time code, and signs in with it. There is **no role picker**.
- **The backend decides the role and dashboard** (student / doctor / teaching
  assistant / quality) from the database. The app only routes to the dashboard
  the server returns.
- **Authorization is enforced by the backend on every request.** Hiding a screen
  in the app is a convenience, not a security control.
- Answers cite **document name + page number**, support follow-ups, and show an
  explicit insufficient-evidence notice instead of guessing. Similarity scores
  are used internally and are never displayed as answer confidence.

## Requirements

- Flutter 3.19+ (Dart 3.3+); Material 3.
- A running backend (`uvicorn backend.main:app --port 8020`).

## First run / project scaffolding

The repository contains the Dart sources only. Generate the platform folders
once (Android/iOS/web runners, `.dart_tool`, etc.):

```bash
cd mobile/flutter_app
flutter create .          # adds android/, ios/, web/ … without overwriting lib/
flutter pub get
flutter run
```

Then point the app at your backend. The default is the Android emulator alias
for the host machine (`http://10.0.2.2:8020`). Override it without editing code:

```bash
# Android emulator (default)
flutter run

# Desktop/web or a physical device on the same network
flutter run --dart-define=API_BASE_URL=http://192.168.1.20:8020
```

`lib/core/app_config.dart` documents the value. Never put LLM keys or database
credentials in the app.

## What the app does

| Screen | Purpose |
| --- | --- |
| Login | Request a one-time code, verify it, receive access + refresh tokens. |
| Overview | Role-specific dashboard returned by the backend (`dashboard` field). |
| Assistant | Streaming chat (`/chat/ask/stream`) with citations, warnings and insufficient-evidence notices; new-chat and conversation continuation. |
| Documents | Permission-filtered document list; upload is shown only when the server grants `upload_documents`. |
| Quality | Standards and evidence gaps; only shown when the server grants `quality_tools`. |
| Settings | Server-derived role, scope (university/faculty/department), permissions, sign out. |

Conversation history is reachable from the dashboards; sessions are owned by the
signed-in user and foreign conversations are rejected by the backend (403).

## Endpoints used

- `POST /auth/request-code`
- `POST /auth/verify-code` (alias of `/auth/verify`)
- `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`
- `GET /conversations`, `POST /conversations`, `DELETE /conversations/{id}`
- `GET /conversations/{id}/messages`
- `POST /chat/ask` and `POST /chat/ask/stream` (SSE: `start`, `sources`, `delta`, `done`, `error`)
- `GET /documents`, `POST /documents` (multipart)
- `GET /quality/standards`, `GET /quality/gaps`

Tokens are stored with `flutter_secure_storage`. A 401 triggers one
refresh-and-retry; a failed refresh returns the user to the login screen.

## Notes on this workspace

Flutter/Dart are **not installed in the development workspace where this code
was written**, so the app was reviewed manually rather than compiled. When an
SDK is available, run:

```bash
flutter analyze
flutter test
```

The backend regression suite (which covers the endpoints above) is run with:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -q
```
