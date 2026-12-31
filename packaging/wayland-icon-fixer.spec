%global _version %{?version_override:%{version_override}}%{!?version_override:1.0.0}

Name:           wayland-icon-fixer
Version:        %{_version}
Release:        1%{?dist}
Summary:        Fix generic Wayland and XWayland taskbar icons in KDE Plasma

License:        MIT
URL:            https://github.com/example/wayland-icon-fixer
BuildArch:      noarch

Requires:       python3 >= 3.10
Requires:       python3-qt6

%description
A PyQt6 utility for KDE Plasma (Wayland) that fixes generic Wayland and
XWayland taskbar icons by adding StartupWMClass, creating KWin window rules,
creating app_id symlinks, or generating Steam SDL launch options.

%install
mkdir -p %{buildroot}%{_bindir}
mkdir -p %{buildroot}%{_datadir}/%{name}
mkdir -p %{buildroot}%{_datadir}/applications

install -m 0755 %{_sourcedir}/wayland_icon_fixer.py %{buildroot}%{_datadir}/%{name}/wayland_icon_fixer.py
install -m 0644 %{_sourcedir}/wayland-icon-fixer.desktop %{buildroot}%{_datadir}/applications/wayland-icon-fixer.desktop
install -Dm 0644 %{_sourcedir}/LICENSE %{buildroot}%{_datadir}/licenses/%{name}/LICENSE
install -Dm 0644 %{_sourcedir}/README.md %{buildroot}%{_datadir}/doc/%{name}/README.md

cat > %{buildroot}%{_bindir}/%{name} <<'EOF'
#!/usr/bin/env sh
exec /usr/bin/python3 /usr/share/wayland-icon-fixer/wayland_icon_fixer.py "$@"
EOF
chmod 0755 %{buildroot}%{_bindir}/%{name}

%files
%{_bindir}/%{name}
%{_datadir}/%{name}/wayland_icon_fixer.py
%{_datadir}/applications/wayland-icon-fixer.desktop
%{_datadir}/licenses/%{name}/LICENSE
%{_datadir}/doc/%{name}/README.md

%changelog
* Thu Dec 31 2026 Serhii <serhii@users.noreply.github.com> - 1.0.0-1
- Initial RPM package
