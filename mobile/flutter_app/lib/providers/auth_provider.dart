import 'package:flutter/foundation.dart';

import '../models/user.dart';
import '../services/api_client.dart';
import '../services/session_store.dart';

enum AuthStatus { booting, unauthenticated, authenticated }

class AuthProvider extends ChangeNotifier {
  final ApiClient api;
  final SessionStore store;

  AuthStatus _status = AuthStatus.booting;
  AppUser? _user;
  String? _error;
  bool _busy = false;

  AuthProvider({ApiClient? api, SessionStore? store})
      : api = api ?? ApiClient(),
        store = store ?? SessionStore() {
    this.api.onTokensRefreshed = (access, refresh) => this.store.updateTokens(
          accessToken: access,
          refreshToken: refresh,
        );
    this.api.onSessionExpired = _handleExpired;
  }

  AuthStatus get status => _status;
  AppUser? get user => _user;
  String? get error => _error;
  bool get busy => _busy;

  Future<void> bootstrap() async {
    final stored = await store.read();
    if (stored == null) {
      _status = AuthStatus.unauthenticated;
      notifyListeners();
      return;
    }

    api.setSession(access: stored.accessToken, refresh: stored.refreshToken);
    try {
      final user = await api.me();
      _user = user;
      await store.save(
        accessToken: api.accessToken ?? stored.accessToken,
        refreshToken: api.refreshToken ?? stored.refreshToken,
        user: user,
      );
      _status = AuthStatus.authenticated;
    } on ApiException catch (exc) {
      if (exc.statusCode == 401) {
        await _clear();
        return;
      }
      _user = stored.user;
      _status = AuthStatus.authenticated;
    } catch (_) {
      _user = stored.user;
      _status = AuthStatus.authenticated;
    }
    notifyListeners();
  }

  Future<String?> requestCode(String email) async {
    _runBusy();
    try {
      return await api.requestCode(email);
    } finally {
      _doneBusy();
    }
  }

  Future<bool> verifyCode(String email, String code) async {
    _runBusy();
    try {
      final session = await api.verifyCode(email, code);
      final user = session.user ?? await api.me();
      _user = user;
      await store.save(
        accessToken: session.accessToken,
        refreshToken: session.refreshToken,
        user: user,
      );
      _status = AuthStatus.authenticated;
      _error = null;
      notifyListeners();
      return true;
    } catch (exc) {
      _error = _message(exc);
      notifyListeners();
      return false;
    } finally {
      _doneBusy();
    }
  }

  Future<bool> demoLogin(String key) async {
    _runBusy();
    try {
      final session = await api.demoLogin(key);
      final user = session.user ?? await api.me();
      _user = user;
      await store.save(
        accessToken: session.accessToken,
        refreshToken: session.refreshToken,
        user: user,
      );
      _status = AuthStatus.authenticated;
      _error = null;
      notifyListeners();
      return true;
    } catch (exc) {
      _error = _message(exc);
      notifyListeners();
      return false;
    } finally {
      _doneBusy();
    }
  }

  Future<String?> register({
    required String email,
    required String name,
    required String role,
    String? fullNameAr,
    String? phone,
    String? gender,
    String? dateOfBirth,
    String? nationalId,
    String? studentId,
    String? employeeId,
    String? facultyName,
    String? departmentName,
    String? academicYear,
    String? level,
    String? address,
    String? city,
    String? governorate,
    String? notes,
  }) async {
    _runBusy();
    try {
      final debug = await api.register(
        email: email,
        name: name,
        role: role,
        fullNameAr: fullNameAr,
        phone: phone,
        gender: gender,
        dateOfBirth: dateOfBirth,
        nationalId: nationalId,
        studentId: studentId,
        employeeId: employeeId,
        facultyName: facultyName,
        departmentName: departmentName,
        academicYear: academicYear,
        level: level,
        address: address,
        city: city,
        governorate: governorate,
        notes: notes,
      );
      _error = null;
      notifyListeners();
      return debug;
    } catch (exc) {
      _error = _message(exc);
      notifyListeners();
      rethrow;
    } finally {
      _doneBusy();
    }
  }

  Future<void> refreshUser() async {
    if (_user == null) return;
    try {
      final user = await api.me();
      _user = user;
      final access = api.accessToken;
      final refresh = api.refreshToken;
      if (access != null && refresh != null) {
        await store.save(accessToken: access, refreshToken: refresh, user: user);
      }
      notifyListeners();
    } catch (_) {}
  }

  Future<void> logout() async {
    await api.logout();
    await _clear();
  }

  void clearError() {
    _error = null;
    notifyListeners();
  }

  void _runBusy() {
    _busy = true;
    _error = null;
    notifyListeners();
  }

  void _doneBusy() {
    _busy = false;
    notifyListeners();
  }

  Future<void> _handleExpired() async {
    await _clear();
  }

  Future<void> _clear() async {
    api.clearSession();
    _user = null;
    _status = AuthStatus.unauthenticated;
    await store.clear();
    notifyListeners();
  }

  String _message(Object exc) {
    if (exc is ApiException) return exc.message;
    return 'Something went wrong. Please try again.';
  }
}
