import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/app_theme.dart';
import '../providers/auth_provider.dart';
import '../widgets/auth_widgets.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _loginFormKey = GlobalKey<FormState>();
  final _registerFormKey = GlobalKey<FormState>();

  // Login
  final _loginEmail = TextEditingController();
  final _otpCode = TextEditingController();
  bool _codeSent = false;
  String? _debugCode;
  String _selectedLoginRole = 'student';

  // Register
  final _name = TextEditingController();
  final _nameAr = TextEditingController();
  final _regEmail = TextEditingController();
  final _phone = TextEditingController();
  final _nationalId = TextEditingController();
  final _studentId = TextEditingController();
  final _employeeId = TextEditingController();
  final _faculty = TextEditingController();
  final _department = TextEditingController();
  final _academicYear = TextEditingController();
  final _city = TextEditingController();
  final _governorate = TextEditingController();
  final _address = TextEditingController();
  final _notes = TextEditingController();

  bool _isLoginMode = true;
  bool _agreeTerms = false;
  String _selectedRegisterRole = 'student';
  String? _gender;
  String? _level;
  DateTime? _dob;
  String? _localError;
  String? _infoMessage;

  @override
  void dispose() {
    for (final c in [
      _loginEmail,
      _otpCode,
      _name,
      _nameAr,
      _regEmail,
      _phone,
      _nationalId,
      _studentId,
      _employeeId,
      _faculty,
      _department,
      _academicYear,
      _city,
      _governorate,
      _address,
      _notes,
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  String _message(Object exc) {
    final text = exc.toString();
    return text.startsWith('Exception: ') ? text.substring(11) : text;
  }

  String _roleToBackend(String key) {
    switch (key) {
      case 'doctor':
        return 'instructor';
      case 'teaching_assistant':
        return 'teaching_assistant';
      case 'quality':
        return 'quality';
      case 'student':
      default:
        return 'student';
    }
  }

  Future<void> _requestCode() async {
    if (!(_loginFormKey.currentState?.validate() ?? false)) return;
    setState(() {
      _localError = null;
      _infoMessage = null;
    });
    final auth = context.read<AuthProvider>();
    try {
      final debug = await auth.requestCode(_loginEmail.text);
      setState(() {
        _codeSent = true;
        _debugCode = debug;
        _infoMessage = 'تم إرسال رمز الدخول إلى بريدك الإلكتروني.';
      });
      if (debug != null) {
        debugPrint('📧 OTP (dev only): $debug');
      }
    } catch (exc) {
      setState(() => _localError = _message(exc));
    }
  }

  Future<void> _verify() async {
    if (!(_loginFormKey.currentState?.validate() ?? false)) return;
    if (_otpCode.text.trim().length < 4) {
      setState(() => _localError = 'أدخل رمز التحقق.');
      return;
    }
    setState(() {
      _localError = null;
      _infoMessage = null;
    });
    final auth = context.read<AuthProvider>();
    final ok = await auth.verifyCode(_loginEmail.text, _otpCode.text);
    if (!ok && mounted) {
      setState(() => _localError = auth.error ?? 'رمز غير صحيح أو منتهي.');
    }
  }

  Future<void> _demoLogin() async {
    setState(() {
      _localError = null;
      _infoMessage = null;
    });
    final auth = context.read<AuthProvider>();
    final ok = await auth.demoLogin(_selectedLoginRole);
    if (!ok && mounted) {
      setState(() => _localError = auth.error ?? 'الدخول التجريبي غير متاح.');
    }
  }

  Future<void> _register() async {
    if (!(_registerFormKey.currentState?.validate() ?? false)) return;
    if (!_agreeTerms) {
      setState(() =>
          _localError = 'يجب الموافقة على الشروط والأحكام قبل إنشاء الحساب.');
      return;
    }
    setState(() {
      _localError = null;
      _infoMessage = null;
    });
    final auth = context.read<AuthProvider>();
    try {
      final debug = await auth.register(
        email: _regEmail.text,
        name: _name.text,
        role: _roleToBackend(_selectedRegisterRole),
        fullNameAr: _nameAr.text,
        phone: _phone.text,
        gender: _gender,
        dateOfBirth:
            _dob == null ? null : _dob!.toIso8601String().split('T').first,
        nationalId: _nationalId.text,
        studentId: _studentId.text,
        employeeId: _employeeId.text,
        facultyName: _faculty.text,
        departmentName: _department.text,
        academicYear: _academicYear.text,
        level: _level,
        address: _address.text,
        city: _city.text,
        governorate: _governorate.text,
        notes: _notes.text,
      );
      setState(() {
        _isLoginMode = true;
        _codeSent = true;
        _loginEmail.text = _regEmail.text.trim();
        _debugCode = debug;
        _infoMessage =
            'تم إنشاء الحساب بنجاح. تم إرسال رمز الدخول إلى بريدك الإلكتروني.';
      });
      if (debug != null) {
        debugPrint('📧 OTP (dev only): $debug');
      }
    } catch (exc) {
      final msg = _message(exc);
      if (msg.toLowerCase().contains('already exists') ||
          msg.contains('موجود')) {
        setState(() {
          _isLoginMode = true;
          _loginEmail.text = _regEmail.text.trim();
          _localError = 'هذا البريد مسجّل بالفعل. يمكنك تسجيل الدخول.';
        });
      } else {
        setState(() => _localError = msg);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    final busy = auth.busy;
    final isStudent = _selectedRegisterRole == 'student';

    return Directionality(
      textDirection: TextDirection.rtl,
      child: Scaffold(
        body: SafeArea(
          child: Center(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(20),
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 620),
                child: Container(
                  padding: const EdgeInsets.all(22),
                  decoration: BoxDecoration(
                    color: Colors.white,
                    borderRadius: BorderRadius.circular(24),
                    border: Border.all(color: AppColors.border),
                    boxShadow: const [
                      BoxShadow(
                          color: Color(0x12000000),
                          blurRadius: 24,
                          offset: Offset(0, 10))
                    ],
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      AuthBrandBanner(
                        subtitle:
                            'Quality Assurance & Portal Services • بوابة تسجيل الدخول وإنشاء الحساب',
                      ),
                      const SizedBox(height: 18),
                      AuthModeSwitcher(
                        isLogin: _isLoginMode,
                        onChanged: (v) => setState(() {
                          _isLoginMode = v;
                          _localError = null;
                          _infoMessage = null;
                        }),
                      ),
                      const SizedBox(height: 18),
                      if (_isLoginMode)
                        _buildLogin(busy)
                      else
                        _buildRegister(busy, isStudent),
                      if (_infoMessage != null) ...[
                        const SizedBox(height: 12),
                        _messageBox(_infoMessage!,
                            bg: AppColors.emeraldSoft,
                            fg: AppColors.emeraldDark),
                      ],
                      // if (_debugCode != null && _isLoginMode && _codeSent) ...[
                      //   const SizedBox(height: 10),
                      //   _messageBox('وضع التطوير: $_debugCode',
                      //       bg: const Color(0xFFF0F9FF),
                      //       fg: const Color(0xFF075985)),
                      // ],
                      if (_localError != null) ...[
                        const SizedBox(height: 12),
                        _messageBox(_localError!,
                            bg: const Color(0xFFFEF2F2), fg: AppColors.danger),
                      ],
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildLogin(bool busy) {
    // Same left-to-right layout as the Create Account screen.
    return Directionality(
      textDirection: TextDirection.ltr,
      child: Form(
        key: _loginFormKey,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Text(
              'Login • تسجيل الدخول',
              textAlign: TextAlign.center,
              style: TextStyle(
                  fontWeight: FontWeight.w800,
                  fontSize: 14,
                  color: AppColors.text),
            ),
            const SizedBox(height: 6),
            const Text(
              'أدخل بريدك الجامعي وسنرسل لك رمز دخول لمرة واحدة (OTP).',
              textAlign: TextAlign.center,
              textDirection: TextDirection.rtl,
              style:
                  TextStyle(fontSize: 12, color: AppColors.muted, height: 1.6),
            ),
            const SizedBox(height: 14),
            CustomAuthField(
              controller: _loginEmail,
              label: 'University Email',
              labelWidget:
                  _biLabel('University Email', 'البريد الإلكتروني الجامعي'),
              hint: 'student@university.edu.eg',
              icon: Icons.mail_outline,
              keyboardType: TextInputType.emailAddress,
              textDirection: TextDirection.ltr,
              validator: (v) {
                final value = (v ?? '').trim();
                if (value.isEmpty) return 'أدخل البريد الجامعي';
                if (!value.contains('@')) return 'بريد غير صالح';
                return null;
              },
            ),
            if (_codeSent) ...[
              const SizedBox(height: 12),
              CustomAuthField(
                controller: _otpCode,
                label: 'OTP',
                labelWidget: _biLabel('Verification Code (OTP)', 'رمز التحقق'),
                hint: '000000',
                icon: Icons.password_outlined,
                keyboardType: TextInputType.number,
                textDirection: TextDirection.ltr,
                validator: (v) =>
                    (v ?? '').trim().length < 4 ? 'أدخل رمز التحقق' : null,
              ),
            ],
            const SizedBox(height: 14),
            FilledButton(
              onPressed: busy ? null : (_codeSent ? _verify : _requestCode),
              child: busy
                  ? const SizedBox(
                      height: 20,
                      width: 20,
                      child: CircularProgressIndicator(
                          strokeWidth: 2, color: Colors.white))
                  : Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        Text(_codeSent
                            ? 'Login / تسجيل الدخول'
                            : 'Send Code / إرسال رمز الدخول'),
                        const SizedBox(width: 8),
                        const Icon(Icons.arrow_forward, size: 18),
                      ],
                    ),
            ),
            if (_codeSent)
              TextButton(
                onPressed: busy
                    ? null
                    : () => setState(() {
                          _codeSent = false;
                          _otpCode.clear();
                          _debugCode = null;
                        }),
                child: const Text('تغيير البريد الإلكتروني'),
              ),
            const SizedBox(height: 6),
            Directionality(
              textDirection: TextDirection.rtl,
              child: ExpansionTile(
                tilePadding: const EdgeInsets.symmetric(horizontal: 4),
                childrenPadding: const EdgeInsets.only(top: 8),
                title: const Text(
                  'أو ادخل بدور تجريبي',
                  style: TextStyle(
                      fontSize: 13.5,
                      fontWeight: FontWeight.w700,
                      color: AppColors.text),
                ),
                children: [
                  RoleSelectorGrid(
                    selectedKey: _selectedLoginRole,
                    onSelected: (k) => setState(() => _selectedLoginRole = k),
                    illustrated: true,
                  ),
                  const SizedBox(height: 10),
                  OutlinedButton.icon(
                    onPressed: busy ? null : _demoLogin,
                    icon: const Icon(Icons.flash_on_outlined),
                    label: const Text('دخول تجريبي بهذا الدور'),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 10),
            const Divider(height: 1),
            const SizedBox(height: 10),
            Center(
              child: Column(
                children: [
                  GestureDetector(
                    onTap: busy
                        ? null
                        : () => setState(() {
                              _isLoginMode = false;
                              _localError = null;
                              _infoMessage = null;
                            }),
                    child: const Text.rich(
                      TextSpan(children: [
                        TextSpan(text: 'ليس لديك حساب؟ '),
                        TextSpan(
                            text: 'إنشاء حساب',
                            style: TextStyle(
                                color: AppColors.emerald,
                                fontWeight: FontWeight.w700)),
                      ]),
                      style: TextStyle(fontSize: 12, color: AppColors.muted),
                    ),
                  ),
                  const SizedBox(height: 4),
                  GestureDetector(
                    onTap: busy
                        ? null
                        : () => setState(() {
                              _isLoginMode = false;
                              _localError = null;
                              _infoMessage = null;
                            }),
                    child: const Text.rich(
                      TextSpan(children: [
                        TextSpan(text: "Don't have an account? "),
                        TextSpan(
                            text: 'Create Account',
                            style: TextStyle(
                                color: AppColors.emerald,
                                fontWeight: FontWeight.w700)),
                      ]),
                      style: TextStyle(fontSize: 12, color: AppColors.muted),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _biLabel(String en, String ar) {
    const style = TextStyle(
        fontSize: 12.5, fontWeight: FontWeight.w700, color: AppColors.text);
    return Row(
      mainAxisAlignment: MainAxisAlignment.spaceBetween,
      children: [Text(en, style: style), Text(ar, style: style)],
    );
  }

  Widget _buildRegister(bool busy, bool isStudent) {
    // The design is laid out left-to-right (English left, Arabic right).
    return Directionality(
      textDirection: TextDirection.ltr,
      child: Form(
        key: _registerFormKey,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Text(
              'Create New Account • إنشاء حساب جديد',
              textAlign: TextAlign.center,
              style: TextStyle(
                  fontWeight: FontWeight.w800,
                  fontSize: 14,
                  color: AppColors.text),
            ),
            const SizedBox(height: 14),
            CustomAuthField(
              controller: _name,
              label: 'Full Name',
              labelWidget: _biLabel('Full Name', 'الاسم الكامل'),
              hint: 'Ahmed Ali / أحمد علي',
              icon: Icons.person_outline,
              validator: (v) =>
                  (v ?? '').trim().length < 3 ? 'الاسم غير صحيح' : null,
            ),
            const SizedBox(height: 12),
            CustomAuthField(
              controller: _regEmail,
              label: 'University Email',
              labelWidget:
                  _biLabel('University Email', 'البريد الإلكتروني الجامعي'),
              hint: 'student@university.edu.eg',
              icon: Icons.mail_outline,
              keyboardType: TextInputType.emailAddress,
              textDirection: TextDirection.ltr,
              validator: (v) {
                final value = (v ?? '').trim();
                if (value.isEmpty) return 'البريد مطلوب';
                if (!value.contains('@')) return 'بريد غير صالح';
                return null;
              },
            ),
            const SizedBox(height: 18),
            const Text(
              'Select Your Role • اختر دورك',
              textAlign: TextAlign.center,
              style: TextStyle(
                  fontWeight: FontWeight.w800,
                  fontSize: 13.5,
                  color: AppColors.text),
            ),
            const SizedBox(height: 12),
            RoleSelectorGrid(
              selectedKey: _selectedRegisterRole,
              onSelected: (k) => setState(() => _selectedRegisterRole = k),
              illustrated: true,
            ),
            const SizedBox(height: 8),
            Directionality(
              textDirection: TextDirection.rtl,
              child: ExpansionTile(
                tilePadding: const EdgeInsets.symmetric(horizontal: 4),
                childrenPadding: const EdgeInsets.only(top: 8),
                title: const Text(
                  'بيانات إضافية (اختياري)',
                  style: TextStyle(
                      fontSize: 13.5,
                      fontWeight: FontWeight.w700,
                      color: AppColors.text),
                ),
                children: [
                  _twoCols(
                    CustomAuthField(
                        controller: _nameAr,
                        label: 'الاسم بالعربية',
                        hint: 'أحمد محمد علي',
                        icon: Icons.person_outline),
                    CustomAuthField(
                        controller: _phone,
                        label: 'رقم الهاتف',
                        hint: '01xxxxxxxxx',
                        icon: Icons.phone_outlined,
                        keyboardType: TextInputType.phone,
                        textDirection: TextDirection.ltr),
                  ),
                  const SizedBox(height: 12),
                  _twoCols(
                    isStudent
                        ? CustomAuthField(
                            controller: _studentId,
                            label: 'الرقم الجامعي / Student ID',
                            hint: '2024xxxx',
                            icon: Icons.badge_outlined,
                            textDirection: TextDirection.ltr)
                        : CustomAuthField(
                            controller: _employeeId,
                            label: 'الرقم الوظيفي / Employee ID',
                            hint: 'EMP-xxxx',
                            icon: Icons.badge_outlined,
                            textDirection: TextDirection.ltr),
                    CustomAuthField(
                        controller: _nationalId,
                        label: 'الرقم القومي',
                        hint: 'National ID',
                        icon: Icons.credit_card_outlined,
                        textDirection: TextDirection.ltr),
                  ),
                  const SizedBox(height: 12),
                  _twoCols(
                    CustomAuthField(
                        controller: _faculty,
                        label: 'الكلية',
                        hint: 'كلية الهندسة',
                        icon: Icons.account_balance_outlined),
                    CustomAuthField(
                        controller: _department,
                        label: 'القسم',
                        hint: 'قسم الحاسبات',
                        icon: Icons.apartment_outlined),
                  ),
                  const SizedBox(height: 12),
                  _twoCols(
                      _levelDropdown(),
                      CustomAuthField(
                          controller: _academicYear,
                          label: 'العام الدراسي',
                          hint: '2025/2026',
                          icon: Icons.calendar_month_outlined,
                          textDirection: TextDirection.ltr)),
                  const SizedBox(height: 12),
                  _twoCols(_genderDropdown(), _dobField(context)),
                  const SizedBox(height: 12),
                  _twoCols(
                    CustomAuthField(
                        controller: _city,
                        label: 'المدينة',
                        hint: 'Cairo',
                        icon: Icons.location_city_outlined),
                    CustomAuthField(
                        controller: _governorate,
                        label: 'المحافظة',
                        hint: 'Cairo',
                        icon: Icons.map_outlined),
                  ),
                  const SizedBox(height: 12),
                  CustomAuthField(
                      controller: _address,
                      label: 'العنوان',
                      hint: 'العنوان بالتفصيل',
                      icon: Icons.home_outlined),
                  const SizedBox(height: 12),
                  CustomAuthField(
                      controller: _notes,
                      label: 'ملاحظات',
                      hint: 'أي معلومات إضافية',
                      icon: Icons.notes_outlined),
                ],
              ),
            ),
            const SizedBox(height: 4),
            Row(
              children: [
                Checkbox(
                  value: _agreeTerms,
                  onChanged: (v) => setState(() => _agreeTerms = v ?? false),
                  activeColor: AppColors.emerald,
                  visualDensity: VisualDensity.compact,
                ),
                const Expanded(
                  child: Text(
                    'I agree to the Terms & Conditions / أوافق على الشروط والأحكام',
                    style: TextStyle(
                        fontSize: 12.5, color: AppColors.text, height: 1.4),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            FilledButton(
              onPressed: busy ? null : _register,
              child: busy
                  ? const SizedBox(
                      height: 20,
                      width: 20,
                      child: CircularProgressIndicator(
                          strokeWidth: 2, color: Colors.white))
                  : const Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        Text('Create Account / إنشاء حساب'),
                        SizedBox(width: 8),
                        Icon(Icons.arrow_forward, size: 18),
                      ],
                    ),
            ),
            const SizedBox(height: 14),
            const Divider(height: 1),
            const SizedBox(height: 10),
            Center(
              child: Column(
                children: [
                  GestureDetector(
                    onTap: busy
                        ? null
                        : () => setState(() {
                              _isLoginMode = true;
                              _localError = null;
                              _infoMessage = null;
                            }),
                    child: const Text.rich(
                      TextSpan(children: [
                        TextSpan(text: 'لديك حساب بالفعل؟ '),
                        TextSpan(
                            text: 'تسجيل الدخول',
                            style: TextStyle(
                                color: AppColors.emerald,
                                fontWeight: FontWeight.w700)),
                      ]),
                      style: TextStyle(fontSize: 12, color: AppColors.muted),
                    ),
                  ),
                  const SizedBox(height: 4),
                  GestureDetector(
                    onTap: busy
                        ? null
                        : () => setState(() {
                              _isLoginMode = true;
                              _localError = null;
                              _infoMessage = null;
                            }),
                    child: const Text.rich(
                      TextSpan(children: [
                        TextSpan(text: 'Already have an account? '),
                        TextSpan(
                            text: 'Login',
                            style: TextStyle(
                                color: AppColors.emerald,
                                fontWeight: FontWeight.w700)),
                      ]),
                      style: TextStyle(fontSize: 12, color: AppColors.muted),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _twoCols(Widget left, Widget right) {
    return LayoutBuilder(builder: (context, c) {
      if (c.maxWidth < 560) {
        return Column(children: [left, const SizedBox(height: 12), right]);
      }
      return Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(child: left),
        const SizedBox(width: 12),
        Expanded(child: right)
      ]);
    });
  }

  Widget _levelDropdown() {
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const Text('الفرقة / المستوى',
          style: TextStyle(
              fontSize: 13,
              fontWeight: FontWeight.w700,
              color: AppColors.text)),
      const SizedBox(height: 6),
      DropdownButtonFormField<String>(
        value: _level,
        items: const [
          DropdownMenuItem(value: 'level_1', child: Text('الفرقة الأولى')),
          DropdownMenuItem(value: 'level_2', child: Text('الفرقة الثانية')),
          DropdownMenuItem(value: 'level_3', child: Text('الفرقة الثالثة')),
          DropdownMenuItem(value: 'level_4', child: Text('الفرقة الرابعة')),
          DropdownMenuItem(value: 'master', child: Text('ماجستير')),
          DropdownMenuItem(value: 'phd', child: Text('دكتوراه')),
          DropdownMenuItem(
              value: 'staff', child: Text('عضو هيئة تدريس / إداري')),
        ],
        onChanged: (v) => setState(() => _level = v),
        decoration: const InputDecoration(
            prefixIcon: Icon(Icons.stairs_outlined, color: Color(0xFF64748B))),
      ),
    ]);
  }

  Widget _genderDropdown() {
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const Text('النوع',
          style: TextStyle(
              fontSize: 13,
              fontWeight: FontWeight.w700,
              color: AppColors.text)),
      const SizedBox(height: 6),
      DropdownButtonFormField<String>(
        value: _gender,
        items: const [
          DropdownMenuItem(value: 'male', child: Text('ذكر')),
          DropdownMenuItem(value: 'female', child: Text('أنثى')),
        ],
        onChanged: (v) => setState(() => _gender = v),
        decoration: const InputDecoration(
            prefixIcon: Icon(Icons.wc_outlined, color: Color(0xFF64748B))),
      ),
    ]);
  }

  Widget _dobField(BuildContext context) {
    final text = _dob == null ? '' : _dob!.toIso8601String().split('T').first;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const Text('تاريخ الميلاد',
          style: TextStyle(
              fontSize: 13,
              fontWeight: FontWeight.w700,
              color: AppColors.text)),
      const SizedBox(height: 6),
      InkWell(
        onTap: () async {
          final now = DateTime.now();
          final picked = await showDatePicker(
            context: context,
            initialDate: _dob ?? DateTime(now.year - 20, 1, 1),
            firstDate: DateTime(1950, 1, 1),
            lastDate: now,
            helpText: 'اختر تاريخ الميلاد',
          );
          if (picked != null) setState(() => _dob = picked);
        },
        child: InputDecorator(
          decoration: const InputDecoration(
              prefixIcon: Icon(Icons.cake_outlined, color: Color(0xFF64748B))),
          child: Text(text.isEmpty ? 'YYYY-MM-DD' : text,
              style: TextStyle(
                  color: text.isEmpty ? AppColors.muted : AppColors.text)),
        ),
      ),
    ]);
  }

  Widget _messageBox(String text, {required Color bg, required Color fg}) {
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
          color: bg,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: fg.withOpacity(0.15))),
      child: Text(text,
          style: TextStyle(color: fg, fontWeight: FontWeight.w600, height: 1.5),
          textAlign: TextAlign.center),
    );
  }
}
