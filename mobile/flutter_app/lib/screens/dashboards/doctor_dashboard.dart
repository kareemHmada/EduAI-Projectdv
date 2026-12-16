import 'package:flutter/material.dart';

import '../../models/user.dart';
import '../../services/api_client.dart';
import '../../widgets/role_overview.dart';
import '../chat_screen.dart';
import '../documents_screen.dart';

class DoctorDashboard extends StatefulWidget {
  final AppUser user;
  final ApiClient api;

  const DoctorDashboard({super.key, required this.user, required this.api});

  @override
  State<DoctorDashboard> createState() => _DoctorDashboardState();
}

class _DoctorDashboardState extends State<DoctorDashboard> {
  List<KpiItem> _kpis = [];
  bool _loadingKpis = true;

  @override
  void initState() {
    super.initState();
    _loadKpis();
  }

  Future<void> _loadKpis() async {
    try {
      final documents = await widget.api.listDocuments();
      final conversations = await widget.api.listConversations();

      if (!mounted) return;
      setState(() {
        _kpis = [
          KpiItem(
            label: 'Documents',
            value: '${documents.length}',
            icon: Icons.folder_copy_outlined,
          ),
          KpiItem(
            label: 'Conversations',
            value: '${conversations.length}',
            icon: Icons.chat_bubble_outline,
          ),
        ];
        _loadingKpis = false;
      });
    } catch (_) {
      if (mounted) setState(() => _loadingKpis = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return RoleOverview(
      user: widget.user,
      headline: 'Lead your courses with evidence',
      summary:
          'Review course specifications and reports, compare planned outcomes with what was actually delivered, '
          'and prepare improvements grounded in the university documents you are allowed to see.',
      kpis: _loadingKpis ? [] : _kpis,
      actions: [
        OverviewAction(
          icon: Icons.chat_bubble_outline,
          title: 'Ask the assistant',
          description:
              'Ask about course specs, assessment rules, learning outcomes or reports.',
          onTap: () => _openChat(context),
        ),
        OverviewAction(
          icon: Icons.fact_check_outlined,
          title: 'Review a course',
          description:
              'Compare a course specification with its latest report and highlight gaps.',
          onTap: () => _openChat(
            context,
            'Compare the course specification with the latest course report and list the main gaps, with citations.',
          ),
        ),
        OverviewAction(
          icon: Icons.quiz_outlined,
          title: 'Draft revision questions',
          description:
              'Create student revision questions from the permitted course material.',
          onTap: () => _openChat(
            context,
            'Create ten revision questions from the course material, with an answer key and citations.',
          ),
        ),
        OverviewAction(
          icon: Icons.folder_copy_outlined,
          title: 'My documents',
          description:
              'Browse permitted documents and upload course files for indexing.',
          onTap: () => Navigator.of(context).push(
            MaterialPageRoute(
                builder: (_) =>
                    DocumentsScreen(api: widget.api, user: widget.user)),
          ),
        ),
      ],
      notes: const [
        'Your role and faculty scope are read from the database after login. They cannot be chosen in the app.',
        'The assistant only retrieves documents you are permitted to see; the backend repeats this check on every request.',
        'Uploaded files inherit your faculty and department unless a quality officer or admin assigns another scope.',
      ],
    );
  }

  void _openChat(BuildContext context, [String? prompt]) {
    Navigator.of(context).push(
      MaterialPageRoute(
        builder: (_) => ChatScreen(
            api: widget.api, user: widget.user, initialQuestion: prompt),
      ),
    );
  }
}
