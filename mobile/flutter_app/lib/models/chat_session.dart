class ChatSession {
  final int id;
  final String title;
  final DateTime? updatedAt;

  const ChatSession({required this.id, required this.title, this.updatedAt});

  factory ChatSession.fromJson(Map<String, dynamic> json) => ChatSession(
        id: (json['id'] as num).toInt(),
        title: (json['title'] ?? '').toString(),
        updatedAt: json['updated_at'] != null ? DateTime.tryParse(json['updated_at'].toString()) : null,
      );
}
