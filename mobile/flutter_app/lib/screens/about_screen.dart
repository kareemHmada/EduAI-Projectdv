import 'package:flutter/material.dart';

class AboutScreen extends StatelessWidget {
  const AboutScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final team = [
      _TeamMember(
        name: 'Mohamed Saeed Mohamed Hassan Ahmed',
        imageUrl: 'assets/team/mohamed_saeed.jpg',
        icon: Icons.engineering,
        color: const Color(0xFF0F6B4F),
      ),
      _TeamMember(
        name: 'Kareem Hamada Abdelgawad Mohamed',
        imageUrl: 'assets/team/kareem.jpg',
        icon: Icons.analytics,
        color: const Color(0xFFB45309),
      ),
      _TeamMember(
        name: 'Mohamed Ashraf Qorani Youssef',
        imageUrl: 'assets/team/mohamed_ashraf.jpg',
        icon: Icons.picture_as_pdf,
        color: const Color(0xFFDC2626),
      ),
      _TeamMember(
        name: 'Hamada Mohi El-Din Khamis Farag',
        imageUrl: 'assets/team/hamada.jpg',
        icon: Icons.storage,
        color: const Color(0xFF2563EB),
      ),
      _TeamMember(
        name: 'Osama El-Sayed Ali Gebr',
        imageUrl: 'assets/team/osama.jpg',
        icon: Icons.phone_android,
        color: const Color(0xFF0891B2),
      ),
      _TeamMember(
        name: 'Ibrahim Habashi Ibrahim Abdel-Wahhab',
        imageUrl: 'assets/team/ibrahim_habashi.jpg',
        icon: Icons.phone_android,
        color: const Color(0xFF7C3AED),
      ),
      _TeamMember(
        name: 'Mohamed Abdullah Abdel-Khaleq Zayed',
        imageUrl: 'assets/team/mohamed_abdullah.jpg',
        icon: Icons.phone_android,
        color: const Color(0xFF059669),
      ),
      _TeamMember(
        name: 'Ibrahim Ahmed Ibrahim Youssef',
        imageUrl: 'assets/team/ibrahim_abu_youssef.jpg',
        icon: Icons.quiz,
        color: const Color(0xFFEA580C),
      ),
    ];

    return Scaffold(
      appBar: AppBar(
        title: const Text('About'),
        centerTitle: true,
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          // ==== Header ====
          Container(
            padding: const EdgeInsets.all(24),
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(20),
              gradient: const LinearGradient(
                colors: [Color(0xFF0F6B4F), Color(0xFF0A4D39)],
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
              ),
            ),
            child: Column(
              children: [
                Container(
                  width: 64,
                  height: 64,
                  decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(18),
                    boxShadow: const [
                      BoxShadow(
                          color: Color(0x220D7A63),
                          blurRadius: 18,
                          offset: Offset(0, 8)),
                    ],
                  ),
                  child: ClipRRect(
                    borderRadius: BorderRadius.circular(18),
                    child: Image.asset(
                      'assets/logo.jpeg',
                      width: 64,
                      height: 64,
                      fit: BoxFit.contain,
                    ),
                  ),
                ),
                const SizedBox(height: 16),
                const Text(
                  'Smart University Quality Assistant',
                  textAlign: TextAlign.center,
                  style: TextStyle(
                    color: Colors.white,
                    fontWeight: FontWeight.w900,
                    fontSize: 18,
                  ),
                ),
                const SizedBox(height: 8),
                const Text(
                  'An intelligent educational platform powered by RAG & LLM',
                  textAlign: TextAlign.center,
                  style: TextStyle(
                      color: Colors.white70, fontSize: 12.5, height: 1.5),
                ),
                const SizedBox(height: 12),
                Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                  decoration: BoxDecoration(
                    color: Colors.white.withOpacity(0.2),
                    borderRadius: BorderRadius.circular(999),
                  ),
                  child: const Text(
                    'Version 1.0.0',
                    style: TextStyle(
                        color: Colors.white,
                        fontSize: 11,
                        fontWeight: FontWeight.w700),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 24),

          // ==== Team Section ====
          const Text(
            'Meet the Team',
            style: TextStyle(
              fontWeight: FontWeight.w800,
              fontSize: 16,
              color: Color(0xFF1E293B),
            ),
          ),
          const SizedBox(height: 12),

          // ==== شبكة الصور (2 في الصف) ====
          GridView.builder(
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            itemCount: team.length,
            gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
              crossAxisCount: 2,
              crossAxisSpacing: 10,
              mainAxisSpacing: 10,
              childAspectRatio: 0.82,
            ),
            itemBuilder: (context, i) => _TeamCard(member: team[i]),
          ),

          const SizedBox(height: 24),

          // ==== Tech Stack ====
          const Text(
            'Built With',
            style: TextStyle(
              fontWeight: FontWeight.w800,
              fontSize: 16,
              color: Color(0xFF1E293B),
            ),
          ),
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: const [
              _TechChip(label: 'FastAPI'),
              _TechChip(label: 'PostgreSQL'),
              _TechChip(label: 'Flutter'),
              _TechChip(label: 'ChromaDB'),
              _TechChip(label: 'BGE-M3'),
              _TechChip(label: 'Groq LLM'),
              _TechChip(label: 'RAG'),
              _TechChip(label: 'RBAC'),
            ],
          ),

          const SizedBox(height: 24),

          // ==== Footer ====
          Center(
            child: Text(
              '© 2026 Smart University Quality Assistant',
              style: TextStyle(fontSize: 11, color: Colors.grey.shade500),
            ),
          ),
        ],
      ),
    );
  }
}

class _TeamMember {
  final String name;
  final String imageUrl;
  final IconData icon;
  final Color color;

  const _TeamMember({
    required this.name,
    required this.imageUrl,
    required this.icon,
    required this.color,
  });
}

class _TeamCard extends StatelessWidget {
  final _TeamMember member;

  const _TeamCard({required this.member});

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: const Color(0xFFE2E8F0)),
        boxShadow: const [
          BoxShadow(
              color: Color(0x08000000), blurRadius: 6, offset: Offset(0, 2)),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // === الصورة (مربعة) ===
          Expanded(
            child: ClipRRect(
              borderRadius:
                  const BorderRadius.vertical(top: Radius.circular(14)),
              child: Image.asset(
                member.imageUrl,
                fit: BoxFit.cover,
                alignment: Alignment.topCenter,
                width: double.infinity,
                errorBuilder: (_, __, ___) => Container(
                  color: member.color.withOpacity(0.1),
                  child: Icon(member.icon, color: member.color, size: 42),
                ),
              ),
            ),
          ),
          // === الاسم (خط أكبر) ===
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 10),
            child: Text(
              member.name,
              textAlign: TextAlign.center,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                fontWeight: FontWeight.w800,
                fontSize: 14,
                color: Color(0xFF1E293B),
                height: 1.3,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _TechChip extends StatelessWidget {
  final String label;

  const _TechChip({required this.label});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      decoration: BoxDecoration(
        color: const Color(0xFFF0FDF4),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: const Color(0xFFBBF7D0)),
      ),
      child: Text(
        label,
        style: const TextStyle(
          fontSize: 12,
          fontWeight: FontWeight.w700,
          color: Color(0xFF166534),
        ),
      ),
    );
  }
}
