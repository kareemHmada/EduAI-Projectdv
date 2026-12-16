class DocumentInfo {
  final int id;
  final String title;
  final String docType;
  final int? year;
  final String language;
  final String accessLevel;
  final String status;
  final int pageCount;
  final int chunkCount;
  final String originalFilename;
  final String createdAt;

  const DocumentInfo({
    required this.id,
    required this.title,
    required this.docType,
    this.year,
    required this.language,
    required this.accessLevel,
    required this.status,
    required this.pageCount,
    required this.chunkCount,
    required this.originalFilename,
    required this.createdAt,
  });

  bool get isIndexed => status == 'indexed';

  factory DocumentInfo.fromJson(Map<String, dynamic> json) => DocumentInfo(
        id: (json['id'] as num).toInt(),
        title: (json['title'] ?? 'Untitled').toString(),
        docType: (json['doc_type'] ?? 'other').toString(),
        year: (json['year'] as num?)?.toInt(),
        language: (json['language'] ?? '').toString(),
        accessLevel: (json['access_level'] ?? 'public').toString(),
        status: (json['status'] ?? 'uploaded').toString(),
        pageCount: (json['page_count'] as num?)?.toInt() ?? 0,
        chunkCount: (json['chunk_count'] as num?)?.toInt() ?? 0,
        originalFilename: (json['original_filename'] ?? '').toString(),
        createdAt: (json['created_at'] ?? '').toString(),
      );
}
