/// Canonical user returned by the backend `/auth/me` and login endpoints.
///
/// The role and dashboard are decided by the backend from the database. The
/// client never offers a role picker.
class AppUser {
  final int id;
  final String email;
  final String name;
  final String role;
  final String dashboard;
  final int? universityId;
  final int? facultyId;
  final int? departmentId;
  final Map<String, bool> capabilities;

  const AppUser({
    required this.id,
    required this.email,
    required this.name,
    required this.role,
    required this.dashboard,
    this.universityId,
    this.facultyId,
    this.departmentId,
    this.capabilities = const {},
  });

  bool can(String capability) => capabilities[capability] ?? false;

  String get roleLabel {
    switch (role) {
      case 'student':
        return 'Student';
      case 'instructor':
        return 'Doctor';
      case 'teaching_assistant':
        return 'Teaching Assistant';
      case 'quality':
        return 'Quality Team';
      case 'admin':
        return 'Administrator';
      default:
        return role;
    }
  }

  String get dashboardLabel {
    switch (dashboard) {
      case 'doctor':
        return 'Doctor Dashboard';
      case 'teaching_assistant':
        return 'Teaching Assistant Dashboard';
      case 'student':
        return 'Student Dashboard';
      case 'quality':
        return 'Quality Dashboard';
      default:
        return 'Dashboard';
    }
  }

  String get initials {
    final parts = name.trim().split(RegExp(r'\s+')).where((p) => p.isNotEmpty).toList();
    if (parts.isEmpty) return '?';
    if (parts.length == 1) return parts.first.characters.first.toUpperCase();
    return (parts.first.characters.first + parts.last.characters.first).toUpperCase();
  }

  factory AppUser.fromJson(Map<String, dynamic> json) {
    final caps = <String, bool>{};
    final rawCaps = json['capabilities'];
    if (rawCaps is Map) {
      rawCaps.forEach((key, value) => caps[key.toString()] = value == true);
    }
    return AppUser(
      id: (json['id'] as num).toInt(),
      email: (json['email'] ?? '').toString(),
      name: (json['name'] ?? '').toString(),
      role: (json['role'] ?? 'student').toString(),
      dashboard: (json['dashboard'] ?? _dashboardFor((json['role'] ?? 'student').toString())).toString(),
      universityId: (json['university_id'] as num?)?.toInt(),
      facultyId: (json['faculty_id'] as num?)?.toInt(),
      departmentId: (json['department_id'] as num?)?.toInt(),
      capabilities: caps,
    );
  }

  Map<String, dynamic> toJson() => {
        'id': id,
        'email': email,
        'name': name,
        'role': role,
        'dashboard': dashboard,
        'university_id': universityId,
        'faculty_id': facultyId,
        'department_id': departmentId,
        'capabilities': capabilities,
      };

  static String _dashboardFor(String role) {
    switch (role) {
      case 'instructor':
        return 'doctor';
      case 'teaching_assistant':
        return 'teaching_assistant';
      case 'student':
        return 'student';
      default:
        return 'quality';
    }
  }
}

/// Small helper so the model does not depend on the `characters` package.
extension _FirstCharacter on String {
  Iterable<String> get characters => runes.map(String.fromCharCode);
}
