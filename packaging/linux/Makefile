# Install Zapret GUI (Linux edition) into $(DESTDIR).
#   make install DESTDIR=... PREFIX=/usr NFQWS=path/to/nfqws VENDOR=path/to/vendor
#   make vendor VENDOR=path/to/vendor
PREFIX     ?= /usr
LIBEXECDIR ?= $(PREFIX)/libexec/zapret-gui
SHAREDIR   ?= $(PREFIX)/share/zapret-gui
UNITDIR    ?= $(PREFIX)/lib/systemd/system
POLKITDIR  ?= $(PREFIX)/share/polkit-1/actions
PYTHON     ?= /usr/bin/python3
ACTION_ID  ?= org.zapretgui.helper
UNIT       ?= zapret-gui.service
NFQWS      ?=
NFQWS_LIB  ?=
VENDOR     ?=
PIP        ?= python3 -m pip

ROOT  := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
FILES := $(ROOT)/packaging/linux/files
SRC   := $(ROOT)/src
CORE  := $(ROOT)/resources/core
HELPER := $(LIBEXECDIR)/zapret-gui-helper
SUBST = sed -e 's|@PYTHON@|$(PYTHON)|g' -e 's|@SHAREDIR@|$(SHAREDIR)|g' \
            -e 's|@HELPER@|$(HELPER)|g' -e 's|@ACTION_ID@|$(ACTION_ID)|g'

.PHONY: install vendor
vendor:
	test -n "$(VENDOR)"
	$(PIP) install --no-compile --target "$(VENDOR)" --only-binary=:all: -r $(ROOT)/packaging/linux/requirements-vendor.txt

install:
	test -n "$(NFQWS)" && test -x "$(NFQWS)"
	install -d -m 0755 "$(DESTDIR)$(SHAREDIR)" "$(DESTDIR)$(LIBEXECDIR)" "$(DESTDIR)$(PREFIX)/bin" \
	    "$(DESTDIR)$(UNITDIR)" "$(DESTDIR)$(POLKITDIR)" "$(DESTDIR)$(PREFIX)/share/applications" \
	    "$(DESTDIR)$(PREFIX)/share/icons/hicolor/256x256/apps" \
	    "$(DESTDIR)$(SHAREDIR)/zapret_gui" "$(DESTDIR)$(SHAREDIR)/core/bin" "$(DESTDIR)$(SHAREDIR)/core/lists" \
	    "$(DESTDIR)$(SHAREDIR)/flags"
	# Python code (only what the Linux edition imports)
	cd "$(SRC)" && find zapret_gui_linux tg_ws_proxy_vendor -name '*.py' -o -name LICENSE | \
	    while read f; do install -D -m 0644 "$$f" "$(DESTDIR)$(SHAREDIR)/$$f"; done
	install -m 0644 "$(SRC)/zapret_gui/__init__.py" "$(SRC)/zapret_gui/telegram_proxy.py" \
	    "$(SRC)/zapret_gui/ai_dns.py" "$(SRC)/zapret_gui/ai_dns_sources.py" "$(SRC)/zapret_gui/hosts_transaction.py" \
	    "$(DESTDIR)$(SHAREDIR)/zapret_gui/"
	# Strategies and payloads (no Windows binaries)
	install -m 0644 "$(CORE)/general.bat" "$(CORE)"/general\ \(*\).bat "$(DESTDIR)$(SHAREDIR)/core/"
	install -m 0644 "$(CORE)"/bin/*.bin "$(DESTDIR)$(SHAREDIR)/core/bin/"
	install -m 0644 "$(CORE)"/lists/*.txt "$(DESTDIR)$(SHAREDIR)/core/lists/"
	install -m 0644 "$(CORE)/LICENSE.txt" "$(DESTDIR)$(SHAREDIR)/core/"
	install -D -m 0644 "$(CORE)/utils/targets.txt" "$(DESTDIR)$(SHAREDIR)/core/utils/targets.txt"
	install -m 0644 "$(CORE)/utils/dpi-suite.json" "$(CORE)/utils/dpi-suite.NOTICE.txt" "$(DESTDIR)$(SHAREDIR)/core/utils/"
	install -m 0644 "$(ROOT)"/resources/flags/*.png "$(ROOT)"/resources/flags/*.ico "$(DESTDIR)$(SHAREDIR)/flags/"
	# Vendored Python dependencies
	if [ -n "$(VENDOR)" ]; then cp -r "$(VENDOR)" "$(DESTDIR)$(SHAREDIR)/vendor"; \
	    find "$(DESTDIR)$(SHAREDIR)/vendor" -type d -exec chmod 0755 {} +; \
	    find "$(DESTDIR)$(SHAREDIR)/vendor" -type f -exec chmod go-w,a+r {} +; fi
	# Engine
	install -m 0755 "$(NFQWS)" "$(DESTDIR)$(LIBEXECDIR)/nfqws"
	if [ -n "$(NFQWS_LIB)" ]; then install -d "$(DESTDIR)$(LIBEXECDIR)/lib" && \
	    install -m 0644 "$(NFQWS_LIB)"/* "$(DESTDIR)$(LIBEXECDIR)/lib/"; fi
	# Launchers and system integration
	$(SUBST) "$(FILES)/zapret-gui.in" > "$(DESTDIR)$(PREFIX)/bin/zapret-gui"
	$(SUBST) "$(FILES)/zapret-gui-helper.in" > "$(DESTDIR)$(HELPER)"
	chmod 0755 "$(DESTDIR)$(PREFIX)/bin/zapret-gui" "$(DESTDIR)$(HELPER)"
	$(SUBST) "$(FILES)/zapret-gui.service.in" > "$(DESTDIR)$(UNITDIR)/$(UNIT)"
	$(SUBST) "$(FILES)/org.zapretgui.helper.policy.in" > "$(DESTDIR)$(POLKITDIR)/$(ACTION_ID).policy"
	chmod 0644 "$(DESTDIR)$(UNITDIR)/$(UNIT)" "$(DESTDIR)$(POLKITDIR)/$(ACTION_ID).policy"
	install -m 0644 "$(FILES)/zapret-gui.desktop" "$(DESTDIR)$(PREFIX)/share/applications/zapret-gui.desktop"
	install -m 0644 "$(FILES)/zapret-gui.png" "$(DESTDIR)$(PREFIX)/share/icons/hicolor/256x256/apps/zapret-gui.png"
