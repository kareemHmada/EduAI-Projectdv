import 'package:flutter/material.dart';

import '../../models/user.dart';
import '../../services/api_client.dart';
import '../../widgets/role_overview.dart';
import '../chat_history_screen.dart';
import '../chat_screen.dart';

class StudentDashboard extends StatefulWidget {
  final AppUser user;
  final ApiClient api;

  const StudentDashboard({super.key, required this.user, required this.api});

  @override
  State<StudentDashboard> createState() => _StudentDashboardState();
}

class _StudentDashboardState extends State<StudentDashboard> {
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
      headline: 'Understand your program',
      summary:
          'Ask about regulations, graduation requirements, course specifications and learning outcomes. '
          'Every answer is based on documents the university has made available to you.',
      kpis: _loadingKpis ? [] : _kpis,
      actions: [
        OverviewAction(
          icon: Icons.chat_bubble_outline,
          title: 'Ask a question',
          description:
              'Ask about regulations, courses, credit hours or graduation requirements.',
          onTap: () => _openChat(context),
        ),
        OverviewAction(
          icon: Icons.menu_book_outlined,
          title: 'Explore a course',
          description:
              'Find the learning outcomes, topics and assessment of a course.',
          onTap: () => _openChat(
            context,
            'What are the learning outcomes, topics and assessment methods of the course I am asking about?',
          ),
        ),
        OverviewAction(
          icon: Icons.rule_outlined,
          title: 'Check regulations',
          description:
              'Ask about attendance, exams, grading or graduation rules.',
          onTap: () => _openChat(
            context,
            'Summarize the attendance rules, exam rules and graduation requirements in the university regulations.',
          ),
        ),
        OverviewAction(
          icon: Icons.history,
          title: 'My conversations',
          description: 'Continue a previous conversation with the assistant.',
          onTap: () => Navigator.of(context).push(
            MaterialPageRoute(
                builder: (_) =>
                    ChatHistoryScreen(api: widget.api, user: widget.user)),
          ),
        ),
      ],
      notes: const [
        'Students cannot upload or replace official documents.',
        'The assistant only uses documents the student role is allowed to see; restricted quality documents are excluded.',
        'Similarity scores are used internally for ranking and are never shown as answer confidence.',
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
