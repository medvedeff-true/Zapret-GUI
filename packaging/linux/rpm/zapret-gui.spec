# Built by tools/build_linux.py inside a Fedora or openSUSE container.
%global debug_package %{nil}
%global __brp_python_bytecompile %{nil}
%undefine __brp_mangle_shebangs
# Vendored Python wheels: no automatic requires/provides from them.
%global __requires_exclude_from ^%{_datadir}/zapret-gui/vendor/.*$
%global __provides_exclude_from ^%{_datadir}/zapret-gui/vendor/.*$

Name:           zapret-gui
Version:        %{version}
Release:        1%{?dist}
Summary:        Graphical front-end for zapret DPI bypass (nfqws)
License:        LicenseRef-Unspecified AND MIT
URL:            https://github.com/medvedeff-true/Zapret-GUI
Source0:        %{name}-%{version}.tar.gz
ExclusiveArch:  x86_64

BuildRequires:  gcc make curl python3-pip
BuildRequires:  libnetfilter_queue-devel libmnl-devel zlib-devel
Requires:       python3 >= 3.10
%if 0%{?suse_version}
Requires:       python3-PyQt6
%else
Requires:       python3-pyqt6
%endif
Requires:       nftables polkit systemd

%description
Zapret GUI runs zapret's nfqws with the bundled Flowseal strategies,
manages user host/IP lists, Game Filter, autostart and Telegram mode.

%prep
%setup -q

%build
packaging/linux/build_nfqws.sh build/nfqws
make -C packaging/linux vendor VENDOR=$PWD/build/vendor

%install
make -C packaging/linux install DESTDIR=%{buildroot} PREFIX=/usr \
    NFQWS=$PWD/build/nfqws/nfqws VENDOR=$PWD/build/vendor

%post
systemctl daemon-reload >/dev/null 2>&1 || :

%preun
if [ $1 -eq 0 ]; then
    systemctl disable --now zapret-gui.service >/dev/null 2>&1 || :
    nft delete table inet zapretgui >/dev/null 2>&1 || :
    /usr/libexec/zapret-gui/zapret-gui-helper ai-dns-remove >/dev/null 2>&1 || :
fi

%postun
systemctl daemon-reload >/dev/null 2>&1 || :
if [ $1 -ge 1 ]; then
    systemctl try-restart zapret-gui.service >/dev/null 2>&1 || :
else
    rm -rf /etc/zapret-gui /var/lib/zapret-gui
fi

%files
%license resources/core/LICENSE.txt
%{_bindir}/zapret-gui
%{_libexecdir}/zapret-gui/
%{_datadir}/zapret-gui/
%{_prefix}/lib/systemd/system/zapret-gui.service
%{_datadir}/polkit-1/actions/org.zapretgui.helper.policy
%{_datadir}/applications/zapret-gui.desktop
%{_datadir}/icons/hicolor/256x256/apps/zapret-gui.png
