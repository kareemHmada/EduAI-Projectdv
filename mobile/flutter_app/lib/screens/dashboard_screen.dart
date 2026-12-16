import 'package:flutter/material.dart';

import '../models/user.dart';
import '../services/api_client.dart';
import 'dashboards/doctor_dashboard.dart';
import 'dashboards/quality_dashboard.dart';
import 'dashboards/student_dashboard.dart';
import 'dashboards/teaching_assistant_dashboard.dart';

/// Chooses the role dashboard from the value returned by the backend.
class DashboardScreen extends StatelessWidget {
  final AppUser user;
  final ApiClient api;

  const DashboardScreen({super.key, required this.user, required this.api});

  @override
  Widget build(BuildContext context) {
    switch (user.dashboard) {
      case 'doctor':
        return DoctorDashboard(user: user, api: api);
      case 'teaching_assistant':
        return TeachingAssistantDashboard(user: user, api: api);
      case 'student':
        return StudentDashboard(user: user, api: api);
      case 'quality':
      default:
        return QualityDashboard(user: user, api: api);
    }
  }
}
