import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../models/user.dart';

/// Persisted tokens + the last user record.
///
/// Tokens are kept in the platform secure storage (Keychain / Keystore).
/// The user record is only a cache so the app can start on the correct
/// dashboard; the backend remains authoritative and `/auth/me` refreshes it.
class StoredSession {
  final String accessToken;
  final String refreshToken;
  final AppUser user;

  const StoredSession({
    required this.accessToken,
    required this.refreshToken,
    required this.user,
  });
}

class SessionStore {
  static const _accessKey = 'sua_access_token';
  static const _refreshKey = 'sua_refresh_token';
  static const _userKey = 'sua_user';

  final FlutterSecureStorage _storage;

  SessionStore({FlutterSecureStorage? storage})
      : _storage = storage ?? const FlutterSecureStorage();

  Future<void> save({
    required String accessToken,
    required String refreshToken,
    required AppUser user,
  }) async {
    await _storage.write(key: _accessKey, value: accessToken);
    await _storage.write(key: _refreshKey, value: refreshToken);
    await _storage.write(key: _userKey, value: jsonEncode(user.toJson()));
  }

  Future<void> updateTokens({
    required String accessToken,
    required String refreshToken,
  }) async {
    await _storage.write(key: _accessKey, value: accessToken);
    await _storage.write(key: _refreshKey, value: refreshToken);
  }

  Future<StoredSession?> read() async {
    final access = await _storage.read(key: _accessKey);
    final refresh = await _storage.read(key: _refreshKey);
    final rawUser = await _storage.read(key: _userKey);
    if (access == null || refresh == null || rawUser == null) return null;
    try {
      final data = jsonDecode(rawUser);
      if (data is! Map) return null;
      return StoredSession(
        accessToken: access,
        refreshToken: refresh,
        user: AppUser.fromJson(Map<String, dynamic>.from(data)),
      );
    } catch (_) {
      return null;
    }
  }

  Future<void> clear() async {
    await _storage.delete(key: _accessKey);
    await _storage.delete(key: _refreshKey);
    await _storage.delete(key: _userKey);
  }
}
