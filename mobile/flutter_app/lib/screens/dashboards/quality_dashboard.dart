import 'package:flutter/material.dart';

import '../../models/user.dart';
import '../../services/api_client.dart';
import '../../widgets/role_overview.dart';
import '../chat_screen.dart';
import '../documents_screen.dart';
import '../quality_screen.dart';

class QualityDashboard extends StatefulWidget {
  final AppUser user;
  final ApiClient api;

  const QualityDashboard({super.key, required this.user, required this.api});

  @override
  State<QualityDashboard> createState() => _QualityDashboardState();
}

class _QualityDashboardState extends State<QualityDashboard> {
  List<KpiItem> _kpis = [];
  bool _loadingKpis = true;

  @override
  void initState() {
    super.initState();
    _loadKpis();
  }

  Future<void> _loadKpis() async {
    try {
      final standards = await widget.api.listQualityStandards();
      final gaps = await widget.api.qualityGaps();
      final coverage = gaps['coverage'] is Map
          ? Map<String, dynamic>.from(gaps['coverage'] as Map)
          : <String, dynamic>{};
      final ratio = (coverage['coverage_ratio'] as num?)?.toDouble() ?? 0;
      final openGaps = (gaps['gaps'] as List? ?? []).length;

      if (!mounted) return;
      setState(() {
        _kpis = [
          KpiItem(
            label: 'Standards',
            value: '${standards.length}',
            icon: Icons.verified_outlined,
          ),
          KpiItem(
            label: 'Coverage',
            value: '${(ratio * 100).toStringAsFixed(0)}%',
            icon: Icons.analytics_outlined,
          ),
          KpiItem(
            label: 'Open gaps',
            value: '$openGaps',
            icon: Icons.report_problem_outlined,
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
      headline: 'Evidence-based quality work',
      summary:
          'Review standards and requirements, find gaps, and ask the assistant for faithful summaries of the '
          'evidence. Final accreditation decisions always remain with a human reviewer.',
      kpis: _loadingKpis ? [] : _kpis,
      actions: [
        OverviewAction(
          icon: Icons.verified_outlined,
          title: 'Quality workspace',
          description:
              'Browse standards, requirements, evidence and identified gaps.',
          onTap: () => Navigator.of(context).push(
            MaterialPageRoute(
                builder: (_) =>
                    QualityScreen(api: widget.api, user: widget.user)),
          ),
        ),
        OverviewAction(
          icon: Icons.analytics_outlined,
          title: 'Compliance review',
          description:
              'Ask structured compliance questions about programs and cohorts.',
          onTap: () => _openChat(
            context,
            'Evaluate the program compliance and summarize which requirements are met, not met, or need more data.',
          ),
        ),
        OverviewAction(
          icon: Icons.chat_bubble_outline,
          title: 'Ask the assistant',
          description:
              'Ask about standards, evidence, course reports or gaps with citations.',
          onTap: () => _openChat(context),
        ),
        OverviewAction(
          icon: Icons.folder_copy_outlined,
          title: 'Quality documents',
          description:
              'Manage quality-only documents, standards and evidence files.',
          onTap: () => Navigator.of(context).push(
            MaterialPageRoute(
                builder: (_) =>
                    DocumentsScreen(api: widget.api, user: widget.user)),
          ),
        ),
      ],
      notes: const [
        'Quality tools are restricted to the quality team and administrators by the backend.',
        'Quality-only documents are never returned to students, doctors or teaching assistants.',
        'The assistant may summarize evidence and flag gaps, but it is instructed not to issue a final accreditation verdict.',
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
