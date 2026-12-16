import 'package:flutter/material.dart';

import '../models/user.dart';
import '../services/api_client.dart';
import 'chat_screen.dart';
import 'dashboard_screen.dart';
import 'documents_screen.dart';
import 'quality_screen.dart';
import 'settings_screen.dart';

class HomeShell extends StatefulWidget {
  final AppUser user;
  final ApiClient api;

  const HomeShell({super.key, required this.user, required this.api});

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int _index = 0;

  @override
  Widget build(BuildContext context) {
    final showQuality = widget.user.can('quality_tools') ||
        widget.user.dashboard == 'quality';

    final tabs = <_Tab>[
      _Tab(
        label: 'Overview',
        icon: Icons.space_dashboard_outlined,
        selectedIcon: Icons.space_dashboard,
        page: Scaffold(
          appBar: AppBar(
            title: const Text('Overview'),
            actions: [
              Padding(
                padding: const EdgeInsets.only(right: 12),
                child: Center(
                  child: Text(
                    widget.user.dashboardLabel,
                    style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: Colors.black54),
                  ),
                ),
              ),
            ],
          ),
          body: DashboardScreen(user: widget.user, api: widget.api),
        ),
      ),
      _Tab(
        label: 'Assistant',
        icon: Icons.chat_bubble_outline,
        selectedIcon: Icons.chat_bubble,
        page: ChatScreen(api: widget.api, user: widget.user),
      ),
      _Tab(
        label: 'Documents',
        icon: Icons.folder_outlined,
        selectedIcon: Icons.folder,
        page: DocumentsScreen(api: widget.api, user: widget.user),
      ),
      if (showQuality)
        _Tab(
          label: 'Quality',
          icon: Icons.verified_outlined,
          selectedIcon: Icons.verified,
          page: QualityScreen(api: widget.api, user: widget.user),
        ),
      _Tab(
        label: 'Settings',
        icon: Icons.settings_outlined,
        selectedIcon: Icons.settings,
        page: SettingsScreen(api: widget.api, user: widget.user),
      ),
    ];

    final selected = _index < tabs.length ? _index : 0;

    return Scaffold(
      body: IndexedStack(
        index: selected,
        children: tabs.map((tab) => tab.page).toList(),
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: selected,
        onDestinationSelected: (value) => setState(() => _index = value),
        destinations: tabs
            .map(
              (tab) => NavigationDestination(
                icon: Icon(tab.icon),
                selectedIcon: Icon(tab.selectedIcon),
                label: tab.label,
              ),
            )
            .toList(),
      ),
    );
  }
}

class _Tab {
  final String label;
  final IconData icon;
  final IconData selectedIcon;
  final Widget page;

  const _Tab({
    required this.label,
    required this.icon,
    required this.selectedIcon,
    required this.page,
  });
}
