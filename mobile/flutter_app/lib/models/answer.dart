/// A retrieved passage that supports an answer.
class AnswerSource {
  final int index;
  final int? chunkId;
  final int? documentId;
  final String documentTitle;
  final int? pageNumber;
  final double score;
  final String snippet;
  final bool cited;

  const AnswerSource({
    required this.index,
    this.chunkId,
    this.documentId,
    required this.documentTitle,
    this.pageNumber,
    this.score = 0,
    this.snippet = '',
    this.cited = false,
  });

  String get label {
    final page = pageNumber == null ? '' : ', page $pageNumber';
    return '[$index] $documentTitle$page';
  }

  factory AnswerSource.fromJson(Map<String, dynamic> json) => AnswerSource(
        // `/chat/ask` uses `index`; persisted history uses `source_index`.
        index: (json['index'] as num?)?.toInt() ??
            (json['source_index'] as num?)?.toInt() ??
            0,
        chunkId: (json['chunk_id'] as num?)?.toInt(),
        documentId: (json['document_id'] as num?)?.toInt(),
        documentTitle: (json['document_title'] ?? 'Document').toString(),
        pageNumber: (json['page_number'] as num?)?.toInt(),
        score: (json['score'] as num?)?.toDouble() ?? 0,
        snippet: (json['snippet'] ?? '').toString(),
        cited: json['cited'] == true,
      );
}

/// Full (non-streaming) answer returned by `/chat/ask` and the session alias.
class AskResult {
  final int conversationId;
  final int messageId;
  final String answer;
  final List<AnswerSource> sources;
  final int retrieved;
  final bool llmCalled;
  final String llm;
  final bool notEnoughInformation;
  final bool citationsValid;
  final List<int> invalidCitations;
  final bool grounded;
  final String? warning;

  const AskResult({
    required this.conversationId,
    required this.messageId,
    required this.answer,
    required this.sources,
    required this.retrieved,
    required this.llmCalled,
    required this.llm,
    required this.notEnoughInformation,
    required this.citationsValid,
    required this.invalidCitations,
    required this.grounded,
    this.warning,
  });

  factory AskResult.fromJson(Map<String, dynamic> json) => AskResult(
        conversationId: (json['conversation_id'] as num?)?.toInt() ?? 0,
        messageId: (json['message_id'] as num?)?.toInt() ?? 0,
        answer: (json['answer'] ?? '').toString(),
        sources: (json['sources'] as List? ?? const [])
            .whereType<Map>()
            .map((item) => AnswerSource.fromJson(Map<String, dynamic>.from(item)))
            .toList(),
        retrieved: (json['retrieved'] as num?)?.toInt() ?? 0,
        llmCalled: json['llm_called'] == true,
        llm: (json['llm'] ?? '').toString(),
        notEnoughInformation: json['not_enough_information'] == true,
        citationsValid: json['citations_valid'] != false,
        invalidCitations: (json['invalid_citations'] as List? ?? const [])
            .whereType<num>()
            .map((n) => n.toInt())
            .toList(),
        grounded: json['grounded'] != false,
        warning: json['warning']?.toString(),
      );
}

/// One Server-Sent Event from `/chat/ask/stream`.
class ChatStreamEvent {
  /// start | sources | delta | done | error
  final String type;
  final int? conversationId;
  final List<AnswerSource> sources;
  final String text;
  final AskResult? result;
  final String? error;
  final int? statusCode;

  const ChatStreamEvent({
    required this.type,
    this.conversationId,
    this.sources = const [],
    this.text = '',
    this.result,
    this.error,
    this.statusCode,
  });

  factory ChatStreamEvent.fromSse(String event, Map<String, dynamic> data) {
    switch (event) {
      case 'start':
        return ChatStreamEvent(
          type: 'start',
          conversationId: (data['conversation_id'] as num?)?.toInt(),
        );
      case 'sources':
        return ChatStreamEvent(
          type: 'sources',
          sources: (data['sources'] as List? ?? const [])
              .whereType<Map>()
              .map((item) => AnswerSource.fromJson(Map<String, dynamic>.from(item)))
              .toList(),
        );
      case 'delta':
        return ChatStreamEvent(type: 'delta', text: (data['text'] ?? '').toString());
      case 'done':
        return ChatStreamEvent(type: 'done', result: AskResult.fromJson(data));
      case 'error':
        return ChatStreamEvent(
          type: 'error',
          error: (data['message'] ?? 'The stream failed.').toString(),
          statusCode: (data['status'] as num?)?.toInt(),
        );
      default:
        return ChatStreamEvent(type: event);
    }
  }
}
