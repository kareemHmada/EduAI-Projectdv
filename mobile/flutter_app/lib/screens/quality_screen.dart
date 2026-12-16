import 'package:flutter/material.dart';

import '../models/user.dart';
import '../services/api_client.dart';
import 'chat_screen.dart';

class QualityScreen extends StatefulWidget {
  final ApiClient api;
  final AppUser user;

  const QualityScreen({super.key, required this.api, required this.user});

  @override
  State<QualityScreen> createState() => _QualityScreenState();
}

class _QualityScreenState extends State<QualityScreen> {
  List<Map<String, dynamic>> _standards = [];
  Map<String, dynamic> _gaps = {};
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final results = await Future.wait([
        widget.api.listQualityStandards(),
        widget.api.qualityGaps(),
      ]);
      if (!mounted) return;
      setState(() {
        _standards = results[0] as List<Map<String, dynamic>>;
        _gaps = results[1] as Map<String, dynamic>;
      });
    } catch (exc) {
      if (mounted) setState(() => _error = _message(exc));
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  String _message(Object exc) {
    final text = exc.toString();
    return text.startsWith('Exception: ') ? text.substring(11) : text;
  }

  @override
  Widget build(BuildContext context) {
    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Quality workspace'),
          actions: [
            IconButton(
              tooltip: 'Ask the quality assistant',
              onPressed: () => Navigator.of(context).push(
                MaterialPageRoute(
                  builder: (_) => ChatScreen(
                    api: widget.api,
                    user: widget.user,
                    initialQuestion:
                        'Summarize the quality standards and evidence gaps, with citations.',
                  ),
                ),
              ),
              icon: const Icon(Icons.auto_awesome_outlined),
            ),
            IconButton(
                onPressed: _loading ? null : _load,
                icon: const Icon(Icons.refresh)),
          ],
          bottom: const TabBar(
            tabs: [
              Tab(text: 'Standards'),
              Tab(text: 'Gaps'),
            ],
          ),
        ),
        body: _loading
            ? const Center(child: CircularProgressIndicator())
            : _error != null
                ? Center(
                    child: Padding(
                      padding: const EdgeInsets.all(24),
                      child: Text(_error!,
                          style: const TextStyle(color: Colors.red)),
                    ),
                  )
                : TabBarView(
                    children: [
                      _StandardsTab(standards: _standards),
                      _GapsTab(data: _gaps),
                    ],
                  ),
      ),
    );
  }
}

class _StandardsTab extends StatelessWidget {
  final List<Map<String, dynamic>> standards;

  const _StandardsTab({required this.standards});

  @override
  Widget build(BuildContext context) {
    if (standards.isEmpty) {
      return const _Empty(
        icon: Icons.verified_outlined,
        title: 'No quality standards yet',
        message:
            'Create a standard and its requirements with POST /quality/standards, '
            'then the assistant can help map evidence to it.',
      );
    }
    return ListView.separated(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
      itemCount: standards.length,
      separatorBuilder: (_, __) => const SizedBox(height: 10),
      itemBuilder: (context, index) {
        final standard = standards[index];
        final requirements = (standard['requirements'] as List? ?? const []);
        return Card(
          color: Colors.white,
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  (standard['title'] ?? 'Standard').toString(),
                  style: const TextStyle(
                      fontWeight: FontWeight.w800, fontSize: 15),
                ),
                const SizedBox(height: 4),
                Text(
                  [
                    if (standard['code'] != null) standard['code'].toString(),
                    if (standard['issuer'] != null)
                      standard['issuer'].toString(),
                    if (standard['year'] != null) standard['year'].toString(),
                  ].join(' • '),
                  style: const TextStyle(fontSize: 11, color: Colors.black54),
                ),
                if ((standard['description'] ?? '').toString().isNotEmpty) ...[
                  const SizedBox(height: 8),
                  Text(
                    standard['description'].toString(),
                    style: const TextStyle(
                        fontSize: 12, color: Colors.black87, height: 1.35),
                  ),
                ],
                const SizedBox(height: 10),
                Text(
                  '${requirements.length} requirements',
                  style: const TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w700,
                      color: Color(0xFF166534)),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}

class _GapsTab extends StatelessWidget {
  final Map<String, dynamic> data;

  const _GapsTab({required this.data});

  @override
  Widget build(BuildContext context) {
    final gaps = (data['gaps'] as List? ?? const []).whereType<Map>().toList();
    final coverage = data['coverage'] is Map
        ? Map<String, dynamic>.from(data['coverage'] as Map)
        : <String, dynamic>{};

    final totalRequirements =
        (coverage['total_requirements'] as num?)?.toInt() ?? 0;
    final hasRequirements = totalRequirements > 0;

    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
      children: [
        if (!hasRequirements) ...[
          // === حالة: مفيش متطلبات ===
          Container(
            padding: const EdgeInsets.all(20),
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(20),
              color: const Color(0xFFF1F5F9),
              border: Border.all(color: const Color(0xFFE2E8F0)),
            ),
            child: Column(
              children: [
                const Icon(Icons.info_outline,
                    size: 40, color: Color(0xFF64748B)),
                const SizedBox(height: 12),
                const Text(
                  'No requirements yet',
                  style: TextStyle(
                    fontWeight: FontWeight.w800,
                    fontSize: 15,
                    color: Color(0xFF1E293B),
                  ),
                ),
                const SizedBox(height: 6),
                const Text(
                  'Add standards and requirements to track evidence coverage and gaps.',
                  textAlign: TextAlign.center,
                  style: TextStyle(
                    fontSize: 12.5,
                    color: Color(0xFF64748B),
                    height: 1.5,
                  ),
                ),
              ],
            ),
          ),
        ] else ...[
          // === حالة: فيه متطلبات ===
          Container(
            padding: const EdgeInsets.all(20),
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(20),
              gradient: const LinearGradient(
                colors: [Color(0xFF0F6B4F), Color(0xFF0A4D39)],
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
              ),
              boxShadow: const [
                BoxShadow(
                  color: Color(0x1A0F6B4F),
                  blurRadius: 12,
                  offset: Offset(0, 4),
                ),
              ],
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'Evidence coverage',
                  style: TextStyle(
                    color: Colors.white70,
                    fontSize: 12,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  '${((coverage['coverage_ratio'] as num?)?.toDouble() ?? 0) * 100}%',
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 34,
                    fontWeight: FontWeight.w900,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  '${coverage['requirements_with_confirmed_evidence'] ?? 0} of '
                  '$totalRequirements requirements have confirmed evidence.',
                  style: const TextStyle(color: Colors.white70, fontSize: 12),
                ),
              ],
            ),
          ),
        ],
        const SizedBox(height: 16),
        if (gaps.isEmpty)
          const _Empty(
            icon: Icons.check_circle_outline,
            title: 'No open gaps',
            message:
                'Every requirement currently has at least one confirmed evidence item, '
                'or no requirements have been created yet.',
          )
        else
          ...gaps.map(
            (gap) => Container(
              margin: const EdgeInsets.only(bottom: 10),
              decoration: BoxDecoration(
                color: Colors.white,
                borderRadius: BorderRadius.circular(14),
                border: Border.all(color: const Color(0xFFE2E8F0)),
              ),
              child: ListTile(
                leading: Container(
                  padding: const EdgeInsets.all(8),
                  decoration: BoxDecoration(
                    color: const Color(0xFFFEF3C7),
                    borderRadius: BorderRadius.circular(10),
                  ),
                  child: const Icon(
                    Icons.report_problem_outlined,
                    color: Color(0xFFB45309),
                    size: 20,
                  ),
                ),
                title: Text(
                  (gap['text'] ?? 'Requirement').toString(),
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w600,
                    color: Color(0xFF1E293B),
                  ),
                ),
                subtitle: Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(
                    '${gap['suggested_evidence'] ?? 0} suggested evidence item(s) awaiting human review',
                    style:
                        const TextStyle(fontSize: 11, color: Color(0xFF64748B)),
                  ),
                ),
              ),
            ),
          ),
      ],
    );
  }
}

class _Empty extends StatelessWidget {
  final IconData icon;
  final String title;
  final String message;

  const _Empty(
      {required this.icon, required this.title, required this.message});

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(28),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 44, color: Colors.black26),
            const SizedBox(height: 12),
            Text(title, style: const TextStyle(fontWeight: FontWeight.w800)),
            const SizedBox(height: 6),
            Text(
              message,
              textAlign: TextAlign.center,
              style: const TextStyle(
                  fontSize: 12, color: Colors.black54, height: 1.4),
            ),
          ],
        ),
      ),
    );
  }
}
