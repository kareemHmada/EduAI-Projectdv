import 'package:flutter/material.dart';
import '../core/app_theme.dart';

class AuthBrandBanner extends StatelessWidget {
  final String subtitle;
  const AuthBrandBanner({super.key, required this.subtitle});

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
     Container(
  width: 64,
  height: 64,
  decoration: BoxDecoration(
    borderRadius: BorderRadius.circular(18),
    boxShadow: const [
      BoxShadow(color: Color(0x220D7A63), blurRadius: 18, offset: Offset(0, 8))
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
        
        const SizedBox(height: 14),
        const Text(
          'Smart University Quality Assistant',
          textAlign: TextAlign.center,
          style: TextStyle(
              fontSize: 22,
              fontWeight: FontWeight.w800,
              color: AppColors.text,
              height: 1.25),
        ),
        const SizedBox(height: 2),
        // const Text(
        //   'مساعد الجودة الجامعي الذكي',
        //   textAlign: TextAlign.center,
        //   style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: AppColors.text, height: 1.25),
        // ),
        const SizedBox(height: 10),
        Text(
          subtitle,
          textAlign: TextAlign.center,
          style: const TextStyle(
              fontSize: 12.5, color: AppColors.muted, height: 1.6),
        ),
      ],
    );
  }
}

class AuthModeSwitcher extends StatelessWidget {
  final bool isLogin;
  final ValueChanged<bool> onChanged;
  const AuthModeSwitcher(
      {super.key, required this.isLogin, required this.onChanged});

  @override
  Widget build(BuildContext context) {
    // Same visual order as the design: Login on the left, Create Account on the right.
    return Directionality(
      textDirection: TextDirection.ltr,
      child: Container(
        padding: const EdgeInsets.all(5),
        decoration: BoxDecoration(
          color: const Color(0xFFF1F5F4),
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: AppColors.border),
        ),
        child: Row(
          children: [
            Expanded(
                child: _tab(
                    'تسجيل الدخول', 'Login', isLogin, () => onChanged(true))),
            const SizedBox(width: 6),
            Expanded(
                child: _tab('إنشاء حساب', 'Create Account', !isLogin,
                    () => onChanged(false))),
          ],
        ),
      ),
    );
  }

  Widget _tab(String ar, String en, bool active, VoidCallback onTap) {
    final fg = active ? Colors.white : AppColors.muted;
    return InkWell(
      borderRadius: BorderRadius.circular(10),
      onTap: onTap,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 160),
        padding: const EdgeInsets.symmetric(vertical: 10),
        decoration: BoxDecoration(
          color: active ? AppColors.emerald : Colors.transparent,
          borderRadius: BorderRadius.circular(10),
        ),
        alignment: Alignment.center,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(ar,
                style: TextStyle(
                    fontWeight: FontWeight.w800, fontSize: 14, color: fg)),
            Text(en,
                style: TextStyle(
                    fontWeight: FontWeight.w600,
                    fontSize: 11,
                    color: fg.withOpacity(0.9))),
          ],
        ),
      ),
    );
  }
}

class RoleOption {
  final String key; // backend key
  final String labelAr;
  final String labelEn;
  final IconData icon;
  final Color tint; // soft background of the illustration panel
  final Color accent; // icon colour
  const RoleOption(
      this.key, this.labelAr, this.labelEn, this.icon, this.tint, this.accent);
}

const authRoleOptions = <RoleOption>[
  RoleOption('student', 'طالب', 'Student', Icons.school_outlined,
      Color(0xFFE8F2FF), Color(0xFF2563EB)),
  RoleOption('doctor', 'دكتور', 'Doctor', Icons.medical_services_outlined,
      Color(0xFFE7F8F0), Color(0xFF059669)),
  RoleOption('teaching_assistant', 'مساعد تدريس', 'Teaching Assistant',
      Icons.assignment_ind_outlined, Color(0xFFFFF1DF), Color(0xFFEA580C)),
  // Admin cannot self-register (backend blocks privilege escalation), so this card maps to the `quality` role.
  RoleOption(
      'quality',
      'مدير الجودة',
      'Quality Admin',
      Icons.admin_panel_settings_outlined,
      Color(0xFFECEBFF),
      Color(0xFF6366F1)),
];

class RoleSelectorGrid extends StatelessWidget {
  final String? selectedKey;
  final ValueChanged<String> onSelected;
  final bool compact;
  final bool illustrated;

  const RoleSelectorGrid({
    super.key,
    required this.selectedKey,
    required this.onSelected,
    this.compact = false,
    this.illustrated = false,
  });

  @override
  Widget build(BuildContext context) {
    return GridView.builder(
      shrinkWrap: true,
      physics: const NeverScrollableScrollPhysics(),
      itemCount: authRoleOptions.length,
      gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
        crossAxisCount: 2,
        crossAxisSpacing: 10,
        mainAxisSpacing: 10,
        // كروت أصغر شوية (عرض أكبر من الارتفاع)
        childAspectRatio: 1.75,
      ),
      itemBuilder: (context, i) {
        final r = authRoleOptions[i];
        final selected = r.key == selectedKey;
        if (illustrated) return _illustratedCard(r, selected);
        return InkWell(
          borderRadius: BorderRadius.circular(14),
          onTap: () => onSelected(r.key),
          child: AnimatedContainer(
            duration: const Duration(milliseconds: 150),
            padding: const EdgeInsets.all(8),
            decoration: BoxDecoration(
              color: selected ? AppColors.emeraldSoft : Colors.white,
              borderRadius: BorderRadius.circular(14),
              border: Border.all(
                color: selected ? AppColors.emerald : AppColors.border,
                width: selected ? 1.5 : 1,
              ),
            ),
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(r.icon,
                    color:
                        selected ? AppColors.emerald : const Color(0xFF64748B),
                    size: 22),
                const SizedBox(height: 4),
                Text(r.labelAr,
                    style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w800,
                        color:
                            selected ? AppColors.emeraldDark : AppColors.text)),
                const SizedBox(height: 2),
                Text(r.labelEn,
                    style:
                        const TextStyle(fontSize: 11, color: AppColors.muted)),
              ],
            ),
          ),
        );
      },
    );
  }

  Widget _illustratedCard(RoleOption r, bool selected) {
    return InkWell(
      borderRadius: BorderRadius.circular(16),
      onTap: () => onSelected(r.key),
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 150),
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
        decoration: BoxDecoration(
          color: selected ? AppColors.emeraldSoft : Colors.white,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(
            color: selected ? AppColors.emerald : AppColors.border,
            width: selected ? 1.5 : 1,
          ),
          boxShadow: const [
            BoxShadow(
                color: Color(0x0A0F172A), blurRadius: 8, offset: Offset(0, 3)),
          ],
        ),
        child: Stack(
          children: [
            Row(
              children: [
                // الأيقونة (نفس التصميم القديم)
                Container(
                  width: 42,
                  height: 42,
                  decoration: BoxDecoration(
                    color: r.tint,
                    borderRadius: BorderRadius.circular(10),
                  ),
                  child: Icon(r.icon, color: r.accent, size: 22),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Text(
                        r.labelAr,
                        style: const TextStyle(
                          fontWeight: FontWeight.w800,
                          fontSize: 12,
                          color: AppColors.text,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        r.labelEn,
                        style: const TextStyle(
                          fontSize: 13, // كبرنا الخط الإنجليزي شوية
                          color: AppColors.muted,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            if (selected)
              Positioned(
                top: 0,
                right: 0,
                child: Container(
                  width: 18,
                  height: 18,
                  decoration: const BoxDecoration(
                    color: AppColors.emerald,
                    shape: BoxShape.circle,
                  ),
                  child: const Icon(Icons.check, size: 12, color: Colors.white),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class CustomAuthField extends StatelessWidget {
  final TextEditingController controller;
  final String label;
  final Widget? labelWidget; // overrides [label] (e.g. bilingual label row)
  final String? hint;
  final IconData icon;
  final TextInputType? keyboardType;
  final bool obscure;
  final Widget? suffix;
  final String? Function(String?)? validator;
  final TextDirection? textDirection;
  final int maxLines;
  const CustomAuthField({
    super.key,
    required this.controller,
    required this.label,
    this.labelWidget,
    this.hint,
    required this.icon,
    this.keyboardType,
    this.obscure = false,
    this.suffix,
    this.validator,
    this.textDirection,
    this.maxLines = 1,
  });

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        labelWidget ??
            Text(label,
                style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                    color: AppColors.text)),
        const SizedBox(height: 6),
        TextFormField(
          controller: controller,
          keyboardType: keyboardType,
          obscureText: obscure,
          validator: validator,
          textDirection: textDirection,
          maxLines: maxLines,
          decoration: InputDecoration(
            hintText: hint,
            prefixIcon: Icon(icon, color: const Color(0xFF64748B)),
            suffixIcon: suffix,
          ),
        ),
      ],
    );
  }
}
