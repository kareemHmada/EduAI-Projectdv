import 'package:flutter/material.dart';
import 'package:file_picker/file_picker.dart'; // <--- ضفنا دي
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';
import '../models/answer.dart';
import '../models/chat_message.dart';
import '../models/user.dart';
import '../services/api_client.dart';
import 'chat_history_screen.dart';

class ChatScreen extends StatefulWidget {
  final ApiClient api;
  final AppUser? user;
  final String? initialQuestion;
  final int? conversationId;
  final String? title;

  const ChatScreen({
    super.key,
    required this.api,
    this.user,
    this.initialQuestion,
    this.conversationId,
    this.title,
  });

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen> {
  final _input = TextEditingController();
  final _scroll = ScrollController();
  final List<ChatMessage> _messages = [];

  int? _conversationId;
  bool _sending = false;
  bool _loadingHistory = false;
  bool _streaming = false;
  String _streamingText = '';
  List<AnswerSource> _streamingSources = const [];
  String? _error;

  @override
  void initState() {
    super.initState();
    _conversationId = widget.conversationId;
    if (widget.conversationId != null) {
      _loadHistory(widget.conversationId!);
    }
    final initial = widget.initialQuestion?.trim();
    if (initial != null && initial.isNotEmpty) {
      WidgetsBinding.instance.addPostFrameCallback((_) => _send(initial));
    }
  }

  @override
  void dispose() {
    _input.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _loadHistory(int conversationId) async {
    setState(() => _loadingHistory = true);
    try {
      final messages = await widget.api.getMessages(conversationId);
      if (!mounted) return;
      setState(() {
        _messages
          ..clear()
          ..addAll(messages);
      });
      _scrollToBottom();
    } catch (exc) {
      if (mounted) setState(() => _error = _message(exc));
    } finally {
      if (mounted) setState(() => _loadingHistory = false);
    }
  }

  Future<void> _send([String? override]) async {
    final text = (override ?? _input.text).trim();
    if (text.isEmpty || _sending) return;

    setState(() {
      _messages.add(ChatMessage(role: 'user', content: text));
      _input.clear();
      _sending = true;
      _streaming = true;
      _streamingText = '';
      _streamingSources = const [];
      _error = null;
    });
    _scrollToBottom();

    try {
      await for (final event
          in widget.api.askStream(text, conversationId: _conversationId)) {
        if (!mounted) return;
        switch (event.type) {
          case 'start':
            setState(() =>
                _conversationId = event.conversationId ?? _conversationId);
            break;
          case 'sources':
            setState(() => _streamingSources = event.sources);
            break;
          case 'delta':
            setState(() => _streamingText += event.text);
            _scrollToBottom();
            break;
          case 'error':
            setState(() => _error = event.error);
            break;
          case 'done':
            final result = event.result;
            if (result != null) {
              setState(() {
                _conversationId = result.conversationId;
                _messages.add(ChatMessage(
                  id: result.messageId,
                  role: 'assistant',
                  content: result.answer,
                  sources: result.sources,
                  notEnoughInformation: result.notEnoughInformation,
                  warning: result.warning,
                ));
                _streamingText = '';
                _streamingSources = const [];
              });
            } else if (_streamingText.trim().isNotEmpty) {
              setState(() {
                _messages.add(ChatMessage(
                  role: 'assistant',
                  content: _streamingText,
                  sources: _streamingSources,
                  warning:
                      'The answer stream ended before the server sent its final status.',
                ));
                _streamingText = '';
                _streamingSources = const [];
              });
            }
            break;
        }
      }
    } on ApiException catch (exc) {
      _keepPartialOrError(exc.message);
    } catch (exc) {
      _keepPartialOrError(_message(exc));
    } finally {
      if (mounted) {
        setState(() {
          _sending = false;
          _streaming = false;
        });
        _scrollToBottom();
      }
    }
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!_scroll.hasClients) return;
      _scroll.animateTo(
        _scroll.position.maxScrollExtent + 120,
        duration: const Duration(milliseconds: 220),
        curve: Curves.easeOut,
      );
    });
  }

  void _keepPartialOrError(String message) {
    if (!mounted) return;
    setState(() {
      if (_streamingText.trim().isNotEmpty) {
        _messages.add(ChatMessage(
          role: 'assistant',
          content: _streamingText,
          sources: _streamingSources,
          warning:
              'The answer stream was interrupted. Review the cited sources before relying on it.',
        ));
        _streamingText = '';
        _streamingSources = const [];
      }
      _error = message;
    });
  }

  void _newChat() {
    setState(() {
      _messages.clear();
      _conversationId = null;
      _streamingText = '';
      _streamingSources = const [];
      _error = null;
      _sending = false;
      _streaming = false;
    });
  }

  // ============ الدالة الجديدة لرفع الملفات ============
  Future<void> _pickAndUploadFile() async {
    try {
      final result = await FilePicker.platform.pickFiles(
        type: FileType.custom,
        allowedExtensions: ['pdf', 'docx', 'jpg', 'jpeg', 'png'],
      );
      if (result == null || result.files.single.path == null) return;

      final file = result.files.single;
      setState(() => _sending = true);

      final uploadedDoc = await widget.api.uploadDocument(
        path: file.path!,
        filename: file.name,
      );

      if (mounted) {
        setState(() {
          _sending = false;
          _messages.add(ChatMessage(
            role: 'user',
            content: 'Uploaded file: ${uploadedDoc.title}',
          ));
        });
        _scrollToBottom();
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('File uploaded: ${uploadedDoc.title}')),
        );
      }
    } catch (exc) {
      if (mounted) {
        setState(() => _sending = false);
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Upload failed: ${_message(exc)}')),
        );
      }
    }
  }
  // =====================================================

  String _message(Object exc) {
    final text = exc.toString();
    return text.startsWith('Exception: ') ? text.substring(11) : text;
  }

  @override
  Widget build(BuildContext context) {
    final title = widget.title?.trim().isNotEmpty == true
        ? widget.title!
        : 'University Assistant';
    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(title, style: const TextStyle(fontWeight: FontWeight.w800)),
            if (widget.user != null)
              Text(
                '${widget.user!.roleLabel} • answers cite permitted documents',
                style: const TextStyle(fontSize: 11, color: Colors.black54),
              ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Chat history',
            onPressed: () {
              Navigator.of(context).push(
                MaterialPageRoute(
                  builder: (_) => ChatHistoryScreen(
                    api: widget.api,
                    user: widget.user!,
                  ),
                ),
              );
            },
            icon: const Icon(Icons.format_list_bulleted),
          ),
          IconButton(
            tooltip: 'New conversation',
            onPressed: _sending ? null : _newChat,
            icon: const Icon(Icons.add_comment_outlined),
          ),
        ],
      ),
      body: Column(
        children: [
          if (_error != null)
            Container(
              width: double.infinity,
              color: const Color(0xFFFEF2F2),
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
              child: Row(
                children: [
                  const Icon(Icons.error_outline,
                      size: 18, color: Color(0xFFB91C1C)),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(_error!,
                        style: const TextStyle(
                            color: Color(0xFFB91C1C), fontSize: 12)),
                  ),
                  IconButton(
                    visualDensity: VisualDensity.compact,
                    onPressed: () => setState(() => _error = null),
                    icon: const Icon(Icons.close, size: 16),
                  ),
                ],
              ),
            ),
          Expanded(
            child: _loadingHistory
                ? const Center(child: CircularProgressIndicator())
                : _messages.isEmpty && !_streaming
                    ? _EmptyState(user: widget.user, onSuggestion: _send)
                    : ListView.builder(
                        controller: _scroll,
                        padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
                        itemCount: _messages.length + (_streaming ? 1 : 0),
                        itemBuilder: (context, index) {
                          if (index >= _messages.length) {
                            return _StreamingBubble(
                              text: _streamingText,
                              sources: _streamingSources,
                            );
                          }
                          return _MessageBubble(message: _messages[index]);
                        },
                      ),
          ),
          SafeArea(
            top: false,
            child: Container(
              color: Colors.white,
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 12),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  // ====== زرار المشبك الجديد ======
                  IconButton(
                    onPressed: _sending ? null : _pickAndUploadFile,
                    icon:
                        const Icon(Icons.attach_file, color: Color(0xFF0F6B4F)),
                    tooltip: 'Attach file',
                  ),
                  // ==============================
                  Expanded(
                    child: TextField(
                      controller: _input,
                      minLines: 1,
                      maxLines: 5,
                      textInputAction: TextInputAction.send,
                      decoration: InputDecoration(
                        hintText:
                            'Ask about regulations, courses, quality evidence...',
                        filled: true,
                        fillColor: const Color(0xFFF3F4F6),
                        border: OutlineInputBorder(
                          borderRadius: BorderRadius.circular(18),
                          borderSide: BorderSide.none,
                        ),
                        contentPadding: const EdgeInsets.symmetric(
                            horizontal: 16, vertical: 12),
                      ),
                      onSubmitted: (_) => _sending ? null : _send(),
                    ),
                  ),
                  const SizedBox(width: 8),
                  IconButton.filled(
                    onPressed: _sending ? null : () => _send(),
                    icon: _sending
                        ? const SizedBox(
                            height: 18,
                            width: 18,
                            child: CircularProgressIndicator(
                                strokeWidth: 2, color: Colors.white),
                          )
                        : const Icon(Icons.send),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _EmptyState extends StatelessWidget {
  final AppUser? user;
  final ValueChanged<String> onSuggestion;

  const _EmptyState({this.user, required this.onSuggestion});
  List<String> _suggestionsFor(AppUser? user) {
    final role = user?.role ?? 'student';
    switch (role) {
      case 'instructor':
        return [
          'Summarize the course specification',
          'What are the learning outcomes in the course?',
          'Compare the course specification with its report',
        ];
      case 'quality':
        return [
          'What are the quality standards?',
          'Summarize the evidence gaps',
          'What are the general attributes of graduates?',
        ];
      case 'teaching_assistant':
        return [
          'Explain the course material',
          'Summarize the lecture topics',
          'What are the assessment methods?',
        ];
      case 'student':
      default:
        return [
          'What are the graduation requirements?',
          'Explain the learning outcomes of my course',
          'What are the attendance rules?',
        ];
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 520),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.auto_awesome_outlined,
                  size: 48, color: Color(0xFF166534)),
              const SizedBox(height: 12),
              Text(
                'Ask about the university documents',
                textAlign: TextAlign.center,
                style: theme.textTheme.titleMedium
                    ?.copyWith(fontWeight: FontWeight.w800),
              ),
              const SizedBox(height: 8),
              Text(
                'The assistant answers only from documents you are permitted to access, '
                'cites the document name and page, and says when the evidence is insufficient.',
                textAlign: TextAlign.center,
                style: theme.textTheme.bodySmall
                    ?.copyWith(color: Colors.black54, height: 1.4),
              ),
              if (user != null) ...[
                const SizedBox(height: 10),
                Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                  decoration: BoxDecoration(
                    color: const Color(0xFFF0FDF4),
                    borderRadius: BorderRadius.circular(999),
                  ),
                  child: Text(
                    'Signed in as ${user!.roleLabel}',
                    style: const TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w700,
                        color: Color(0xFF166534)),
                  ),
                ),
              ],
              const SizedBox(height: 20),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                alignment: WrapAlignment.center,
                children: _suggestionsFor(user).map((text) {
                  return _Suggestion(
                      text: text, onTap: () => onSuggestion(text));
                }).toList(),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Suggestion extends StatelessWidget {
  final String text;
  final VoidCallback onTap;

  const _Suggestion({required this.text, required this.onTap});

  @override
  Widget build(BuildContext context) {
    return ActionChip(
      label: Text(text, style: const TextStyle(fontSize: 12)),
      onPressed: onTap,
    );
  }
}

class _StreamingBubble extends StatelessWidget {
  final String text;
  final List<AnswerSource> sources;

  const _StreamingBubble({required this.text, required this.sources});

  @override
  Widget build(BuildContext context) {
    return Align(
      alignment: Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 6),
        padding: const EdgeInsets.all(14),
        constraints: const BoxConstraints(maxWidth: 620),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: const Color(0xFFE5E7EB)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (text.isEmpty)
              const Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  SizedBox(
                      height: 14,
                      width: 14,
                      child: CircularProgressIndicator(strokeWidth: 2)),
                  SizedBox(width: 8),
                  Text('Searching the permitted documents...'),
                ],
              )
            else
              MarkdownBody(
                data: text,
                styleSheet: MarkdownStyleSheet(
                  p: const TextStyle(
                      fontSize: 14, height: 1.5, color: Color(0xFF1E293B)),
                  strong: const TextStyle(
                      fontWeight: FontWeight.bold, color: Color(0xFF0F6B4F)),
                ),
              ),
            if (sources.isNotEmpty) ...[
              const SizedBox(height: 10),
              _SourceList(sources: sources, citedOnly: false),
            ],
          ],
        ),
      ),
    );
  }
}

class _MessageBubble extends StatelessWidget {
  final ChatMessage message;

  const _MessageBubble({required this.message});

  @override
  Widget build(BuildContext context) {
    final isUser = message.isUser;
    return Align(
      alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 6),
        padding: const EdgeInsets.all(14),
        constraints: const BoxConstraints(maxWidth: 640),
        decoration: BoxDecoration(
          color: isUser ? const Color(0xFF14532D) : Colors.white,
          borderRadius: BorderRadius.circular(16),
          border: isUser ? null : Border.all(color: const Color(0xFFE5E7EB)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (isUser)
              SelectableText(
                message.content,
                style: const TextStyle(color: Colors.white, height: 1.45),
              )
            else
              MarkdownBody(
                data: message.content,
                styleSheet: MarkdownStyleSheet(
                  p: const TextStyle(
                      fontSize: 14, height: 1.5, color: Color(0xFF1E293B)),
                  h1: const TextStyle(
                      fontSize: 18,
                      fontWeight: FontWeight.bold,
                      color: Color(0xFF0F6B4F)),
                  h2: const TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.bold,
                      color: Color(0xFF0F6B4F)),
                  h3: const TextStyle(
                      fontSize: 15,
                      fontWeight: FontWeight.bold,
                      color: Color(0xFF0F6B4F)),
                  listBullet:
                      const TextStyle(fontSize: 14, color: Color(0xFF0F6B4F)),
                  strong: const TextStyle(
                      fontWeight: FontWeight.bold, color: Color(0xFF0F6B4F)),
                  code: const TextStyle(
                      backgroundColor: Color(0xFFF1F5F9), fontSize: 13),
                ),
              ),
            if (message.notEnoughInformation) ...[
              const SizedBox(height: 10),
              Container(
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: const Color(0xFFFFFBEB),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: const Row(
                  children: [
                    Icon(Icons.info_outline,
                        size: 16, color: Color(0xFF92400E)),
                    SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        'The available documents do not contain enough evidence for a reliable answer.',
                        style:
                            TextStyle(fontSize: 12, color: Color(0xFF92400E)),
                      ),
                    ),
                  ],
                ),
              ),
            ],
            if (!isUser && message.sources.isNotEmpty) ...[
              const SizedBox(height: 12),
              _SourceList(sources: message.sources, citedOnly: true),
            ],
            if (!isUser &&
                message.sources.where((s) => s.cited).isEmpty &&
                !message.notEnoughInformation) ...[
              const SizedBox(height: 8),
              const Text(
                'No source was cited for this answer. Treat it as a draft and verify it.',
                style: TextStyle(fontSize: 11, color: Color(0xFF92400E)),
              ),
            ],
            if (!isUser && message.warning != null) ...[
              const SizedBox(height: 8),
              Text(
                message.warning!,
                style: const TextStyle(fontSize: 11, color: Color(0xFF92400E)),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _SourceList extends StatelessWidget {
  final List<AnswerSource> sources;
  final bool citedOnly;

  const _SourceList({required this.sources, required this.citedOnly});

  @override
  Widget build(BuildContext context) {
    final visible =
        citedOnly ? sources.where((s) => s.cited).toList() : sources;
    if (visible.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Text(
          'Sources',
          style: TextStyle(
              fontSize: 11, fontWeight: FontWeight.w800, color: Colors.black54),
        ),
        const SizedBox(height: 6),
        ...visible.map((source) => Container(
              margin: const EdgeInsets.only(bottom: 4),
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
              decoration: BoxDecoration(
                color: const Color(0xFFF0FDF4),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '[${source.index}]',
                    style: const TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w800,
                        color: Color(0xFF166534)),
                  ),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      '${source.documentTitle}${source.pageNumber == null ? '' : ' • page ${source.pageNumber}'}',
                      style: const TextStyle(
                          fontSize: 11, color: Color(0xFF14532D)),
                    ),
                  ),
                  if (!source.cited)
                    const Text('retrieved',
                        style: TextStyle(fontSize: 10, color: Colors.black38)),
                ],
              ),
            )),
      ],
    );
  }
}
