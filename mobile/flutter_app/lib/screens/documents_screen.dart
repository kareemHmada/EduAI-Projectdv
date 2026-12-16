import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../models/document_info.dart';
import '../models/user.dart';
import '../services/api_client.dart';

class DocumentsScreen extends StatefulWidget {
  final ApiClient api;
  final AppUser user;

  const DocumentsScreen({super.key, required this.api, required this.user});

  @override
  State<DocumentsScreen> createState() => _DocumentsScreenState();
}

class _DocumentsScreenState extends State<DocumentsScreen> {
  List<DocumentInfo> _documents = [];
  bool _loading = true;
  bool _uploading = false;
  String? _error;
  String _query = '';

  bool get _canUpload => widget.user.can('upload_documents');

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
      final documents = await widget.api.listDocuments();
      if (!mounted) return;
      setState(() => _documents = documents);
    } catch (exc) {
      if (mounted) setState(() => _error = _message(exc));
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _pickAndUpload() async {
    final result = await FilePicker.platform.pickFiles(
      type: FileType.custom,
      allowedExtensions: const ['pdf', 'docx'],
      withData: false,
      allowMultiple: true,
    );
    if (result == null || result.files.isEmpty) return;
    final files = result.files.where((f) => f.path != null).toList();
    if (files.isEmpty) {
      _snack('Could not read the selected file(s).');
      return;
    }

    final options = await showDialog<_UploadOptions>(
      context: context,
      builder: (_) => _UploadDialog(filename: files.length == 1 ? files.first.name : '${files.length} files selected'),
    );
    if (options == null) return;

    setState(() => _uploading = true);
    var okCount = 0;
    var failCount = 0;
    try {
      for (final file in files) {
        final path = file.path;
        if (path == null) { failCount++; continue; }
        try {
          await widget.api.uploadDocument(
            path: path,
            filename: file.name,
            title: files.length == 1 ? options.title : null,
            docType: options.docType,
            accessLevel: options.accessLevel,
          );
          okCount++;
        } catch (_) {
          failCount++;
        }
      }
      if (failCount == 0) {
        _snack(okCount == 1 ? 'Uploaded and indexed.' : 'Uploaded and indexed $okCount files.');
      } else {
        _snack('Uploaded $okCount, failed $failCount.', error: okCount == 0);
      }
      await _load();
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  Future<void> _deleteDocument(DocumentInfo doc) async {
    final confirm = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Delete document?'),
        content: Text('Are you sure you want to delete "${doc.title}"?'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: Colors.red),
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (confirm != true) return;

    try {
      await widget.api.deleteDocument(doc.id);
      _snack('Document deleted successfully.');
      await _load();
    } catch (exc) {
      _snack('Failed to delete: ${_message(exc)}', error: true);
    }
  }

  void _snack(String message, {bool error = false}) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(message),
        backgroundColor: error ? const Color(0xFFB91C1C) : null,
      ),
    );
  }

  String _message(Object exc) {
    final text = exc.toString();
    return text.startsWith('Exception: ') ? text.substring(11) : text;
  }

  IconData _iconFor(DocumentInfo doc) {
    final type = doc.docType.toLowerCase();
    if (type.contains('regulation')) return Icons.gavel;
    if (type.contains('specification') || type.contains('report')) return Icons.description;
    if (type.contains('standard')) return Icons.verified;
    if (type.contains('survey')) return Icons.assignment;
    return Icons.insert_drive_file;
  }

  Color _colorFor(DocumentInfo doc) {
    final type = doc.docType.toLowerCase();
    if (type.contains('regulation')) return const Color(0xFFB91C1C);
    if (type.contains('specification')) return const Color(0xFF1D4ED8);
    if (type.contains('standard')) return const Color(0xFF166534);
    return const Color(0xFF475569);
  }

  Color _bgFor(DocumentInfo doc) {
    final type = doc.docType.toLowerCase();
    if (type.contains('regulation')) return const Color(0xFFFEE2E2);
    if (type.contains('specification')) return const Color(0xFFDBEAFE);
    if (type.contains('standard')) return const Color(0xFFDCFCE7);
    return const Color(0xFFF1F5F9);
  }

  String _displayTitle(DocumentInfo doc) {
    final t = doc.title.trim();
    if (t.isEmpty || t.length < 3) return 'Untitled Document';
    if (t.length > 30 && !t.contains(' ')) {
      return doc.originalFilename.isNotEmpty ? doc.originalFilename : t;
    }
    return t;
  }

  @override
  Widget build(BuildContext context) {
    final filtered = _query.isEmpty
        ? _documents
        : _documents
            .where((d) =>
                d.title.toLowerCase().contains(_query.toLowerCase()) ||
                d.docType.toLowerCase().contains(_query.toLowerCase()))
            .toList();

    return Scaffold(
      appBar: AppBar(
        title: const Text('Documents'),
        actions: [
          IconButton(onPressed: _loading ? null : _load, icon: const Icon(Icons.refresh)),
        ],
      ),
      floatingActionButton: _canUpload
          ? FloatingActionButton.extended(
              onPressed: _uploading ? null : _pickAndUpload,
              icon: _uploading
                  ? const SizedBox(
                      height: 18,
                      width: 18,
                      child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                    )
                  : const Icon(Icons.upload_file),
              label: Text(_uploading ? 'Uploading...' : 'Upload'),
            )
          : null,
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
            child: TextField(
              onChanged: (value) => setState(() => _query = value.trim()),
              decoration: InputDecoration(
                hintText: 'Search permitted documents',
                prefixIcon: const Icon(Icons.search),
                filled: true,
                fillColor: Colors.white,
                border: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(14),
                  borderSide: BorderSide.none,
                ),
              ),
            ),
          ),
          if (!_canUpload)
            Container(
              width: double.infinity,
              margin: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: const Color(0xFFEFF6FF),
                borderRadius: BorderRadius.circular(12),
              ),
              child: const Text(
                'Your role can browse permitted documents but cannot upload new ones.',
                style: TextStyle(fontSize: 12, color: Color(0xFF1E40AF)),
              ),
            ),
          Expanded(
            child: _loading
                ? const Center(child: CircularProgressIndicator())
                : RefreshIndicator(
                    onRefresh: _load,
                    child: _error != null
                        ? ListView(
                            children: [
                              Padding(
                                padding: const EdgeInsets.all(24),
                                child: Text(_error!, style: const TextStyle(color: Colors.red)),
                              ),
                            ],
                          )
                        : filtered.isEmpty
                            ? ListView(
                                children: [
                                  Padding(
                                    padding: const EdgeInsets.all(32),
                                    child: Center(
                                      child: Text(_query.isEmpty ? 'No permitted documents found.' : 'No documents match "$_query".'),
                                    ),
                                  ),
                                ],
                              )
                            : ListView.separated(
                                padding: const EdgeInsets.fromLTRB(16, 8, 16, 96),
                                itemCount: filtered.length,
                                separatorBuilder: (_, __) => const SizedBox(height: 8),
                                itemBuilder: (context, index) => _DocumentTile(
                                  document: filtered[index],
                                  icon: _iconFor(filtered[index]),
                                  color: _colorFor(filtered[index]),
                                  bg: _bgFor(filtered[index]),
                                  title: _displayTitle(filtered[index]),
                                  onDelete: _canUpload ? () => _deleteDocument(filtered[index]) : null,
                                ),
                              ),
                  ),
          ),
        ],
      ),
    );
  }
}

class _DocumentTile extends StatelessWidget {
  final DocumentInfo document;
  final IconData icon;
  final Color color;
  final Color bg;
  final String title;
  final VoidCallback? onDelete;

  const _DocumentTile({
    required this.document,
    required this.icon,
    required this.color,
    required this.bg,
    required this.title,
    this.onDelete,
  });

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Container(
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: const Color(0xFFE2E8F0)),
        boxShadow: const [
          BoxShadow(
            color: Color(0x08000000),
            blurRadius: 10,
            offset: Offset(0, 4),
          ),
        ],
      ),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Container(
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: bg,
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Icon(icon, color: color, size: 24),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        title,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.titleSmall?.copyWith(
                          fontWeight: FontWeight.w800,
                          fontSize: 15,
                          color: const Color(0xFF1E293B),
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        '${_humanType(document.docType)} • ${document.pageCount} pages',
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: const Color(0xFF64748B),
                          fontSize: 11,
                        ),
                      ),
                    ],
                  ),
                ),
                if (onDelete != null)
                  PopupMenuButton<String>(
                    icon: const Icon(Icons.more_vert, color: Colors.black45),
                    onSelected: (value) {
                      if (value == 'delete') onDelete!();
                    },
                    itemBuilder: (context) => [
                      const PopupMenuItem(
                        value: 'delete',
                        child: Row(
                          children: [
                            Icon(Icons.delete_outline, color: Colors.red, size: 20),
                            SizedBox(width: 8),
                            Text('Delete', style: TextStyle(color: Colors.red)),
                          ],
                        ),
                      ),
                    ],
                  ),
              ],
            ),
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                _Tag(icon: Icons.lock_outline, label: document.accessLevel),
                if (document.year != null)
                  _Tag(icon: Icons.calendar_today_outlined, label: '${document.year}'),
                _Tag(icon: Icons.view_in_ar_outlined, label: '${document.chunkCount} chunks'),
                _StatusChip(status: document.status),
              ],
            ),
          ],
        ),
      ),
    );
  }

  String _humanType(String type) => type.replaceAll('_', ' ');
}

class _Tag extends StatelessWidget {
  final IconData icon;
  final String label;

  const _Tag({required this.icon, required this.label});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
      decoration: BoxDecoration(
        color: const Color(0xFFF1F5F9),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 12, color: const Color(0xFF64748B)),
          const SizedBox(width: 4),
          Text(label, style: const TextStyle(fontSize: 11, color: Color(0xFF64748B))),
        ],
      ),
    );
  }
}

class _StatusChip extends StatelessWidget {
  final String status;

  const _StatusChip({required this.status});

  @override
  Widget build(BuildContext context) {
    final indexed = status == 'indexed';
    final color = indexed
        ? const Color(0xFF166534)
        : status == 'failed'
            ? const Color(0xFFB91C1C)
            : const Color(0xFF92400E);
    final background = indexed
        ? const Color(0xFFDCFCE7)
        : status == 'failed'
            ? const Color(0xFFFEE2E2)
            : const Color(0xFFFEF3C7);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(color: background, borderRadius: BorderRadius.circular(8)),
      child: Text(status, style: TextStyle(fontSize: 10, fontWeight: FontWeight.w800, color: color)),
    );
  }
}

class _UploadOptions {
  final String? title;
  final String docType;
  final String accessLevel;

  const _UploadOptions({this.title, required this.docType, required this.accessLevel});
}

class _UploadDialog extends StatefulWidget {
  final String filename;

  const _UploadDialog({required this.filename});

  @override
  State<_UploadDialog> createState() => _UploadDialogState();
}

class _UploadDialogState extends State<_UploadDialog> {
  late final TextEditingController _title =
      TextEditingController(text: widget.filename.replaceFirst(RegExp(r'\.(pdf|docx)$'), ''));
  String _docType = 'other';
  String _accessLevel = 'public';

  @override
  void dispose() {
    _title.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Upload document'),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(
              controller: _title,
              decoration: const InputDecoration(labelText: 'Title', border: OutlineInputBorder()),
            ),
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              value: _docType,
              decoration: const InputDecoration(labelText: 'Document type', border: OutlineInputBorder()),
              items: const [
                DropdownMenuItem(value: 'other', child: Text('Other')),
                DropdownMenuItem(value: 'regulation', child: Text('Regulation')),
                DropdownMenuItem(value: 'course_specification', child: Text('Course specification')),
                DropdownMenuItem(value: 'course_report', child: Text('Course report')),
                DropdownMenuItem(value: 'program_specification', child: Text('Program specification')),
                DropdownMenuItem(value: 'quality_standard', child: Text('Quality standard')),
                DropdownMenuItem(value: 'survey', child: Text('Survey')),
              ],
              onChanged: (value) => setState(() => _docType = value ?? 'other'),
            ),
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              value: _accessLevel,
              decoration: const InputDecoration(labelText: 'Access level', border: OutlineInputBorder()),
              items: const [
                DropdownMenuItem(value: 'public', child: Text('Public')),
                DropdownMenuItem(value: 'faculty', child: Text('My faculty')),
                DropdownMenuItem(value: 'department', child: Text('My department')),
                DropdownMenuItem(value: 'quality', child: Text('Quality team only')),
              ],
              onChanged: (value) => setState(() => _accessLevel = value ?? 'public'),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
        FilledButton(
          onPressed: () => Navigator.pop(
            context,
            _UploadOptions(
              title: _title.text.trim().isEmpty ? null : _title.text.trim(),
              docType: _docType,
              accessLevel: _accessLevel,
            ),
          ),
          child: const Text('Upload'),
        ),
      ],
    );
  }
}