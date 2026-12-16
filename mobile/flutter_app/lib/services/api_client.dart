import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import '../core/app_config.dart';
import '../models/answer.dart';
import '../models/chat_message.dart';
import '../models/chat_session.dart';
import '../models/document_info.dart';
import '../models/user.dart';

class ApiException implements Exception {
  final int? statusCode;
  final String message;

  const ApiException(this.message, {this.statusCode});

  @override
  String toString() => message;
}

class AuthSession {
  final String accessToken;
  final String refreshToken;
  final AppUser? user;
  final String? dashboard;

  const AuthSession({
    required this.accessToken,
    required this.refreshToken,
    this.user,
    this.dashboard,
  });
}

/// HTTP client for the FastAPI backend.
///
/// * Access + refresh tokens are kept in memory and handed to [SessionStore]
///   by the auth provider.
/// * A 401 triggers one refresh-and-retry. If refresh fails, [onSessionExpired]
///   is called so the UI can return to the login screen.
/// * Streaming uses the same `/chat/ask/stream` SSE endpoint as the web app.
class ApiClient {
  final String baseUrl;
  final http.Client _client;

  String? accessToken;
  String? refreshToken;

  /// Called after a successful refresh so the provider can persist new tokens.
  Future<void> Function(String accessToken, String refreshToken)?
      onTokensRefreshed;

  /// Called when the session cannot be refreshed.
  void Function()? onSessionExpired;

  Future<bool>? _refreshInFlight;

  ApiClient({String? baseUrl, http.Client? client})
      : baseUrl =
            (baseUrl ?? AppConfig.apiBaseUrl).replaceAll(RegExp(r'/+$'), ''),
        _client = client ?? http.Client();

  Map<String, String> get _headers => {
        'Accept': 'application/json',
        if (accessToken != null) 'Authorization': 'Bearer $accessToken',
      };

  Map<String, String> get _jsonHeaders => {
        ..._headers,
        'Content-Type': 'application/json',
      };

  void setSession({required String access, required String refresh}) {
    accessToken = access;
    refreshToken = refresh;
  }

  void clearSession() {
    accessToken = null;
    refreshToken = null;
  }

  Future<http.Response> _send(
    String method,
    String path, {
    Object? body,
    bool auth = true,
  }) async {
    final uri = Uri.parse('$baseUrl$path');
    Future<http.Response> once() {
      final headers = body == null ? _headers : _jsonHeaders;
      final encoded = body == null ? null : jsonEncode(body);
      switch (method) {
        case 'GET':
          return _client.get(uri, headers: headers);
        case 'POST':
          return _client.post(uri, headers: headers, body: encoded);
        case 'PATCH':
          return _client.patch(uri, headers: headers, body: encoded);
        case 'DELETE':
          return _client.delete(uri, headers: headers);
        default:
          throw ArgumentError('Unsupported method $method');
      }
    }

    var response = await once();
    if (auth && response.statusCode == 401 && refreshToken != null) {
      final refreshed = await _refreshTokens();
      if (refreshed) response = await once();
    }
    if (response.statusCode >= 400) throw _exceptionFrom(response);
    return response;
  }

  Future<Map<String, dynamic>> _json(http.Response response) async {
    if (response.body.isEmpty) return {};
    final decoded = jsonDecode(response.body);
    if (decoded is Map) return Map<String, dynamic>.from(decoded);
    return {'data': decoded};
  }

  ApiException _exceptionFrom(http.Response response) {
    String message = 'Request failed (${response.statusCode})';
    try {
      final decoded = jsonDecode(response.body);
      if (decoded is Map && decoded['detail'] != null) {
        message = decoded['detail'].toString();
      } else if (decoded is Map && decoded['message'] != null) {
        message = decoded['message'].toString();
      }
    } catch (_) {
      if (response.body.trim().isNotEmpty) message = response.body.trim();
    }
    if (response.statusCode == 401)
      message = 'Your session expired. Please sign in again.';
    return ApiException(message, statusCode: response.statusCode);
  }

  Future<bool> _refreshTokens() {
    final existing = _refreshInFlight;
    if (existing != null) return existing;
    final future = _doRefresh();
    _refreshInFlight = future;
    future.whenComplete(() => _refreshInFlight = null);
    return future;
  }

  Future<bool> _doRefresh() async {
    final token = refreshToken;
    if (token == null) return false;
    try {
      final response = await _client.post(
        Uri.parse('$baseUrl/auth/refresh'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'refresh_token': token}),
      );
      if (response.statusCode >= 400) {
        clearSession();
        onSessionExpired?.call();
        return false;
      }
      final data = await _json(response);
      final newAccess = data['access_token']?.toString();
      final newRefresh = data['refresh_token']?.toString();
      if (newAccess == null || newRefresh == null) {
        clearSession();
        onSessionExpired?.call();
        return false;
      }
      accessToken = newAccess;
      refreshToken = newRefresh;
      await onTokensRefreshed?.call(newAccess, newRefresh);
      return true;
    } catch (_) {
      return false;
    }
  }

  Future<String?> requestCode(String email) async {
    final response = await _send(
      'POST',
      '/auth/request-code',
      body: {'email': email.trim()},
      auth: false,
    );
    final data = await _json(response);
    return data['debug_code']?.toString();
  }

  Future<AuthSession> verifyCode(String email, String code) async {
    final response = await _send(
      'POST',
      '/auth/verify-code',
      body: {'email': email.trim(), 'code': code.trim()},
      auth: false,
    );
    final data = await _json(response);
    final access = data['access_token']?.toString();
    final refresh = data['refresh_token']?.toString();
    if (access == null || refresh == null) {
      throw const ApiException('The server returned an invalid session.');
    }
    accessToken = access;
    refreshToken = refresh;
    final rawUser = data['user'];
    final user = rawUser is Map
        ? AppUser.fromJson(Map<String, dynamic>.from(rawUser))
        : null;
    return AuthSession(
      accessToken: access,
      refreshToken: refresh,
      user: user,
      dashboard: data['dashboard']?.toString() ?? user?.dashboard,
    );
  }

  Future<AppUser> me() async {
    final response = await _send('GET', '/auth/me');
    return AppUser.fromJson(await _json(response));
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
    final response = await _send(
      'POST',
      '/auth/register',
      body: {
        'email': email.trim(),
        'name': name.trim(),
        'role': role,
        if (fullNameAr != null && fullNameAr.trim().isNotEmpty)
          'full_name_ar': fullNameAr.trim(),
        if (phone != null && phone.trim().isNotEmpty) 'phone': phone.trim(),
        if (gender != null && gender.trim().isNotEmpty) 'gender': gender.trim(),
        if (dateOfBirth != null && dateOfBirth.trim().isNotEmpty)
          'date_of_birth': dateOfBirth.trim(),
        if (nationalId != null && nationalId.trim().isNotEmpty)
          'national_id': nationalId.trim(),
        if (studentId != null && studentId.trim().isNotEmpty)
          'student_id': studentId.trim(),
        if (employeeId != null && employeeId.trim().isNotEmpty)
          'employee_id': employeeId.trim(),
        if (facultyName != null && facultyName.trim().isNotEmpty)
          'faculty_name': facultyName.trim(),
        if (departmentName != null && departmentName.trim().isNotEmpty)
          'department_name': departmentName.trim(),
        if (academicYear != null && academicYear.trim().isNotEmpty)
          'academic_year': academicYear.trim(),
        if (level != null && level.trim().isNotEmpty) 'level': level.trim(),
        if (address != null && address.trim().isNotEmpty)
          'address': address.trim(),
        if (city != null && city.trim().isNotEmpty) 'city': city.trim(),
        if (governorate != null && governorate.trim().isNotEmpty)
          'governorate': governorate.trim(),
        if (notes != null && notes.trim().isNotEmpty) 'notes': notes.trim(),
      },
      auth: false,
    );
    final data = await _json(response);
    return data['debug_code']?.toString();
  }

  Future<void> logout() async {
    final token = refreshToken;
    if (token != null) {
      try {
        await _client.post(
          Uri.parse('$baseUrl/auth/logout'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'refresh_token': token}),
        );
      } catch (_) {
        // Best effort: local tokens are cleared even if the server is offline.
      }
    }
    clearSession();
  }

  // ---------------------------------------------------------------------
  // Conversations
  // ---------------------------------------------------------------------
  Future<List<ChatSession>> listConversations() async {
    final response = await _send('GET', '/conversations');
    final decoded = jsonDecode(response.body);
    if (decoded is! List) return [];
    return decoded
        .whereType<Map>()
        .map((item) => ChatSession.fromJson(Map<String, dynamic>.from(item)))
        .toList();
  }

  Future<ChatSession> createConversation() async {
    final response = await _send('POST', '/conversations');
    return ChatSession.fromJson(await _json(response));
  }

  Future<List<ChatMessage>> getMessages(int conversationId) async {
    final response =
        await _send('GET', '/conversations/$conversationId/messages');
    final decoded = jsonDecode(response.body);
    if (decoded is! List) return [];
    return decoded
        .whereType<Map>()
        .map((item) => ChatMessage.fromJson(Map<String, dynamic>.from(item)))
        .toList();
  }

  Future<void> deleteConversation(int conversationId) async {
    await _send('DELETE', '/conversations/$conversationId');
  }

  // ---------------------------------------------------------------------
  // Chat
  // ---------------------------------------------------------------------
  Future<AskResult> ask(
    String question, {
    int? conversationId,
    int? topK,
  }) async {
    final response = await _send(
      'POST',
      '/chat/ask',
      body: {
        'question': question,
        if (conversationId != null) 'conversation_id': conversationId,
        if (topK != null) 'top_k': topK,
      },
    );
    return AskResult.fromJson(await _json(response));
  }

  Stream<ChatStreamEvent> askStream(
    String question, {
    int? conversationId,
    int? topK,
    bool allowRetry = true,
  }) async* {
    final request = http.Request('POST', Uri.parse('$baseUrl/chat/ask/stream'));
    request.headers.addAll({
      'Accept': 'text/event-stream',
      'Content-Type': 'application/json',
      if (accessToken != null) 'Authorization': 'Bearer $accessToken',
    });
    request.body = jsonEncode({
      'question': question,
      if (conversationId != null) 'conversation_id': conversationId,
      if (topK != null) 'top_k': topK,
    });

    final response = await _client.send(request);
    if (response.statusCode == 401 && allowRetry && await _refreshTokens()) {
      yield* askStream(question,
          conversationId: conversationId, topK: topK, allowRetry: false);
      return;
    }
    if (response.statusCode >= 400) {
      final body = await response.stream.bytesToString();
      final fake = http.Response(body, response.statusCode);
      throw _exceptionFrom(fake);
    }

    var eventName = 'message';
    final dataLines = <String>[];
    final lines =
        response.stream.transform(utf8.decoder).transform(const LineSplitter());

    await for (final line in lines) {
      if (line.isEmpty) {
        if (dataLines.isNotEmpty) {
          final event = _decodeEvent(eventName, dataLines);
          if (event != null) yield event;
        }
        dataLines.clear();
        eventName = 'message';
        continue;
      }
      if (line.startsWith('event:')) {
        eventName = line.substring(6).trim();
      } else if (line.startsWith('data:')) {
        dataLines.add(line.substring(5).trimLeft());
      }
    }
    if (dataLines.isNotEmpty) {
      final event = _decodeEvent(eventName, dataLines);
      if (event != null) yield event;
    }
  }

  ChatStreamEvent? _decodeEvent(String name, List<String> dataLines) {
    try {
      final decoded = jsonDecode(dataLines.join('\n'));
      if (decoded is! Map) return null;
      return ChatStreamEvent.fromSse(name, Map<String, dynamic>.from(decoded));
    } catch (_) {
      return null;
    }
  }

  // ---------------------------------------------------------------------
  // Documents
  // ---------------------------------------------------------------------
  Future<List<DocumentInfo>> listDocuments() async {
    final response = await _send('GET', '/documents');
    final decoded = jsonDecode(response.body);
    if (decoded is! List) return [];
    return decoded
        .whereType<Map>()
        .map((item) => DocumentInfo.fromJson(Map<String, dynamic>.from(item)))
        .toList();
  }

  Future<DocumentInfo> uploadDocument({
    required String path,
    required String filename,
    String? title,
    String docType = 'other',
    String accessLevel = 'public',
  }) async {
    Future<http.StreamedResponse> once() async {
      final request =
          http.MultipartRequest('POST', Uri.parse('$baseUrl/documents'));
      if (accessToken != null)
        request.headers['Authorization'] = 'Bearer $accessToken';
      request.fields['doc_type'] = docType;
      request.fields['access_level'] = accessLevel;
      if (title != null && title.trim().isNotEmpty)
        request.fields['title'] = title.trim();
      request.files.add(
          await http.MultipartFile.fromPath('file', path, filename: filename));
      return _client.send(request);
    }

    var response = await once();
    if (response.statusCode == 401 && await _refreshTokens()) {
      response = await once();
    }
    final body = await response.stream.bytesToString();
    if (response.statusCode >= 400) {
      throw _exceptionFrom(http.Response(body, response.statusCode));
    }
    final decoded = jsonDecode(body);
    final map = decoded is Map
        ? Map<String, dynamic>.from(decoded)
        : <String, dynamic>{};
    final doc = map['document'];
    return DocumentInfo.fromJson(
      doc is Map ? Map<String, dynamic>.from(doc) : map,
    );
  }

  // ==== الدالة الجديدة للمسح ====
  Future<void> deleteDocument(int documentId) async {
    await _send('DELETE', '/documents/$documentId');
  }
  // ==============================

  // ---------------------------------------------------------------------
  // Quality (quality/admin only; the backend enforces this)
  // ---------------------------------------------------------------------
  Future<List<Map<String, dynamic>>> listQualityStandards() async {
    final response = await _send('GET', '/quality/standards');
    final decoded = jsonDecode(response.body);
    if (decoded is! List) return [];
    return decoded
        .whereType<Map>()
        .map((item) => Map<String, dynamic>.from(item))
        .toList();
  }

  Future<Map<String, dynamic>> qualityGaps() async {
    final response = await _send('GET', '/quality/gaps');
    return _json(response);
  }

  Future<AuthSession> demoLogin(String key) async {
    final response = await _send(
      'POST',
      '/auth/demo-login',
      body: {'key': key},
      auth: false,
    );
    final data = await _json(response);
    final access = data['access_token']?.toString();
    final refresh = data['refresh_token']?.toString();
    if (access == null || refresh == null) {
      throw const ApiException('The server returned an invalid session.');
    }
    accessToken = access;
    refreshToken = refresh;
    final rawUser = data['user'];
    final user = rawUser is Map
        ? AppUser.fromJson(Map<String, dynamic>.from(rawUser))
        : null;
    return AuthSession(
      accessToken: access,
      refreshToken: refresh,
      user: user,
      dashboard: data['dashboard']?.toString() ?? user?.dashboard,
    );
  }

  Future<AppUser> updateProfile({required String name}) async {
    final response = await _send(
      'PATCH',
      '/auth/me',
      body: {'name': name},
    );
    return AppUser.fromJson(await _json(response));
  }
}
