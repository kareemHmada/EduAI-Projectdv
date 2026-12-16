import 'package:flutter/material.dart';

import '../../models/user.dart';
import '../../services/api_client.dart';
import '../../widgets/role_overview.dart';
import '../chat_screen.dart';
import '../documents_screen.dart';

class TeachingAssistantDashboard extends StatefulWidget {
  final AppUser user;
  final ApiClient api;

  const TeachingAssistantDashboard(
      {super.key, required this.user, required this.api});

  @override
  State<TeachingAssistantDashboard> createState() =>
      _TeachingAssistantDashboardState();
}

class _TeachingAssistantDashboardState
    extends State<TeachingAssistantDashboard> {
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
      headline: 'Support teaching, grounded in sources',
      summary:
          'Explain course material, prepare tutorials and exercises, and keep every explanation tied to the '
          'documents you are permitted to access.',
      kpis: _loadingKpis ? [] : _kpis,
      actions: [
        OverviewAction(
          icon: Icons.chat_bubble_outline,
          title: 'Explain course material',
          description:
              'Get a clear explanation of a lecture topic with page citations.',
          onTap: () => _openChat(
            context,
            'Explain the main topics in the latest lecture, with citations to the pages that support each point.',
          ),
        ),
        OverviewAction(
          icon: Icons.assignment_outlined,
          title: 'Prepare exercises',
          description:
              'Create tutorial exercises and solutions from permitted course content.',
          onTap: () => _openChat(
            context,
            'Create five tutorial exercises with solutions based on the course material, with citations.',
          ),
        ),
        OverviewAction(
          icon: Icons.summarize_outlined,
          title: 'Summarize a lecture',
          description:
              'Turn long lecture notes into a concise revision summary.',
          onTap: () => _openChat(
            context,
            'Summarize the lecture in clear bullet points for students, with citations to the source pages.',
          ),
        ),
        OverviewAction(
          icon: Icons.folder_copy_outlined,
          title: 'Course documents',
          description: 'Browse or upload permitted teaching material.',
          onTap: () => Navigator.of(context).push(
            MaterialPageRoute(
                builder: (_) =>
                    DocumentsScreen(api: widget.api, user: widget.user)),
          ),
        ),
      ],
      notes: const [
        'The teaching assistant role is separate from the doctor role and gets its own dashboard.',
        'You can only retrieve documents visible to your role, faculty and department.',
        'The assistant must cite document names and page numbers; it is instructed to say when evidence is insufficient.',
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
