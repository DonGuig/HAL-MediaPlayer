# VLC only loads plugins named lib*_plugin.so. Needs libvlccore-dev.
CFLAGS ?= -O2
TARGET := build/libhalmp_peq_plugin.so

$(TARGET): halmp_peq.c peq.c peq.h Makefile
	mkdir -p build
	# Written aside then moved: a player running the old file keeps it intact
	$(CC) -std=gnu11 -Wall -Wextra -fPIC -shared -fvisibility=hidden $(CFLAGS) \
		$$(pkg-config --cflags vlc-plugin) -o $@.tmp halmp_peq.c peq.c \
		$$(pkg-config --libs vlc-plugin) -lm -pthread
	mv $@.tmp $@

.PHONY: clean
clean:
	rm -rf build
