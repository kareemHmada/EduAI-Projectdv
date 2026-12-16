import 'answer.dart';

class ChatMessage {
  final int? id;
  final String role; // user | assistant
  final String content;
  final List<AnswerSource> sources;
  final DateTime? createdAt;
  final bool notEnoughInformation;
  final String? warning;

  const ChatMessage({
    this.id,
    required this.role,
    required this.content,
    this.sources = const [],
    this.createdAt,
    this.notEnoughInformation = false,
    this.warning,
  });

  bool get isUser => role == 'user';

  ChatMessage copyWith({
    int? id,
    String? content,
    List<AnswerSource>? sources,
    bool? notEnoughInformation,
    String? warning,
  }) =>
      ChatMessage(
        id: id ?? this.id,
        role: role,
        content: content ?? this.content,
        sources: sources ?? this.sources,
        createdAt: createdAt,
        notEnoughInformation: notEnoughInformation ?? this.notEnoughInformation,
        warning: warning ?? this.warning,
      );

  factory ChatMessage.fromJson(Map<String, dynamic> json) => ChatMessage(
        id: (json['id'] as num?)?.toInt(),
        role: (json['role'] ?? 'assistant').toString(),
        content: (json['content'] ?? json['answer'] ?? '').toString(),
        sources: (json['sources'] as List? ?? const [])
            .whereType<Map>()
            .map((item) => AnswerSource.fromJson(Map<String, dynamic>.from(item)))
            .toList(),
        createdAt: json['created_at'] != null ? DateTime.tryParse(json['created_at'].toString()) : null,
        notEnoughInformation: json['not_enough_information'] == true,
        warning: json['warning']?.toString(),
      );
}
