class AppConfig {
  // Android emulator -> host machine localhost. Use your server IP on a real device.
  static const String apiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://10.0.2.2:8000',
  );
}
