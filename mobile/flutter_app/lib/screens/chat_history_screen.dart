import 'package:flutter/material.dart';

import '../models/chat_session.dart';
import '../models/user.dart';
import '../services/api_client.dart';
import 'chat_screen.dart';

class ChatHistoryScreen extends StatefulWidget {
  final ApiClient api;
  final AppUser user;

  const ChatHistoryScreen({super.key, required this.api, required this.user});

  @override
  State<ChatHistoryScreen> createState() => _ChatHistoryScreenState();
}

class _ChatHistoryScreenState extends State<ChatHistoryScreen> {
  List<ChatSession> _sessions = [];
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
      final sessions = await widget.api.listConversations();
      if (!mounted) return;
      setState(() => _sessions = sessions);
    } catch (exc) {
      if (mounted) setState(() => _error = _message(exc));
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _delete(ChatSession session) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Delete conversation?'),
        content: const Text('The messages in this conversation will be removed.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Delete')),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      await widget.api.deleteConversation(session.id);
      await _load();
    } catch (exc) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(_message(exc))));
    }
  }

  String _message(Object exc) {
    final text = exc.toString();
    return text.startsWith('Exception: ') ? text.substring(11) : text;
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('My conversations'),
        actions: [IconButton(onPressed: _loading ? null : _load, icon: const Icon(Icons.refresh))],
      ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () async {
          await Navigator.of(context).push(
            MaterialPageRoute(builder: (_) => ChatScreen(api: widget.api, user: widget.user)),
          );
          await _load();
        },
        icon: const Icon(Icons.add_comment_outlined),
        label: const Text('New chat'),
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? Center(
                  child: Padding(
                    padding: const EdgeInsets.all(24),
                    child: Text(_error!, style: const TextStyle(color: Colors.red)),
                  ),
                )
              : _sessions.isEmpty
                  ? const Center(child: Text('No conversations yet.'))
                  : RefreshIndicator(
                      onRefresh: _load,
                      child: ListView.separated(
                        padding: const EdgeInsets.fromLTRB(16, 12, 16, 96),
                        itemCount: _sessions.length,
                        separatorBuilder: (_, __) => const SizedBox(height: 8),
                        itemBuilder: (context, index) {
                          final session = _sessions[index];
                          return Card(
                            color: Colors.white,
                            child: ListTile(
                              leading: const Icon(Icons.chat_bubble_outline, color: Color(0xFF166534)),
                              title: Text(
                                session.title.trim().isEmpty ? 'Untitled conversation' : session.title,
                                maxLines: 2,
                                overflow: TextOverflow.ellipsis,
                              ),
                              subtitle: Text(
                                _relativeTime(session.updatedAt),
                                style: const TextStyle(fontSize: 11),
                              ),
                              onTap: () async {
                                await Navigator.of(context).push(
                                  MaterialPageRoute(
                                    builder: (_) => ChatScreen(
                                      api: widget.api,
                                      user: widget.user,
                                      conversationId: session.id,
                                      title: session.title,
                                    ),
                                  ),
                                );
                                await _load();
                              },
                              trailing: IconButton(
                                tooltip: 'Delete',
                                onPressed: () => _delete(session),
                                icon: const Icon(Icons.delete_outline, size: 20),
                              ),
                            ),
                          );
                        },
                      ),
                    ),
    );
  }

  String _relativeTime(DateTime? value) {
    if (value == null) return '';
    final diff = DateTime.now().difference(value.toLocal());
    if (diff.inMinutes < 1) return 'Just now';
    if (diff.inHours < 1) return '${diff.inMinutes} min ago';
    if (diff.inDays < 1) return '${diff.inHours} h ago';
    if (diff.inDays < 7) return '${diff.inDays} d ago';
    return '${value.toLocal().year}-${value.toLocal().month.toString().padLeft(2, '0')}-'
        '${value.toLocal().day.toString().padLeft(2, '0')}';
  }
}
