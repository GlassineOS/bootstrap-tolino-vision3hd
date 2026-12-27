#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Inside the system: what its init would start, then the session as the devices start it.
export PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root
step() { echo "== $(cut -d' ' -f1 /proc/uptime) $*"; echo "glassine: $*" > /dev/kmsg; }
hostname reader
mkdir -p /run/dbus /run/user /var/log /etc/glassine/sway.d /run/glassine /root/.ssh
cp /run/authorized_keys /root/.ssh/ 2>/dev/null; chmod 700 /root/.ssh
modprobe evdev || step "NO evdev: sway will find no input"
[ "$1" = 1 ] && modprobe ektf2127
udevd --daemon; udevadm trigger --action=add; udevadm settle -t 20
step "devices ready"
dropbear -R -s -E -p 22
dbus-uuidgen --ensure 2>/dev/null; dbus-daemon --system
mkdir -p /etc/NetworkManager/conf.d
printf '[keyfile]\nunmanaged-devices=interface-name:usb*;interface-name:eth*\n' > /etc/NetworkManager/conf.d/00-usb.conf
NetworkManager > /var/log/nm.log 2>&1
step "services started"
if [ ! -e /run/release ]; then
# the display is the kernel's own, drawn without a GPU; the look is the e-ink one
echo kind=drm > /etc/glassine/display.conf
echo kind=epd > /etc/glassine/display-look.conf
echo "no GPU" > /run/glassine/gpu-fallback
echo 'export GLASSINE_DISPLAY_CONF=/etc/glassine/display-look.conf' > /etc/profile.d/reader.sh
if [ "$1" = 1 ]; then
	printf 'output * transform 270 scale 2.65 bg #ffffff solid_color\ninput type:touch map_to_output Unknown-1\n' > /etc/glassine/sway.d/reader.conf
else
	echo 'export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_LIBINPUT_NO_DEVICES=1' >> /etc/profile.d/reader.sh
	printf 'output * mode 1448x1072 transform 270 scale 2.65 bg #ffffff solid_color\n' > /etc/glassine/sway.d/reader.conf
fi
elif [ "$1" != 1 ]; then
	echo 'export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_LIBINPUT_NO_DEVICES=1' > /etc/profile.d/reader.sh
	printf 'output * mode 1448x1072 transform 270 scale 2.65 bg #ffffff solid_color\n' > /etc/glassine/sway.d/90-emulator.conf
fi
# 300 dots per inch, for the emulator: the panel's driver tells its size
H=$(getent passwd reader | cut -d: -f6)
mkdir -p "$H/.config/glassine"
printf '11.811 HEADLESS-1\n' > "$H/.config/glassine/output-density"
chown -R reader:reader "$H/.config"
rm -f /etc/NetworkManager/dispatcher.d/*pkgindex   # there is no network to refresh from
step "session starts"
GLASSINE_USER=reader GLASSINE_NO_DEFAULTS=1 /usr/sbin/glassine-session-sway &
i=0; until pgrep glassine-shell >/dev/null || [ $i -ge 90 ]; do sleep 1; i=$((i + 1)); done
pgrep glassine-shell >/dev/null && step "the bar runs" || step "NO BAR after 90 s"
# in the emulator: do the apps open a window? (KOReader once ran without one)
opens() { # name, window id, command
	W='export XDG_RUNTIME_DIR=/run/user/1000; export SWAYSOCK=$(ls /run/user/1000/sway-ipc.*.sock | head -n 1); swaymsg'
	su -l reader -c "$W exec '$3'" >/dev/null 2>&1; i=0
	until su -l reader -c "$W -t get_tree" 2>/dev/null | grep -qE "\"app_id\": \"($2)\""; do
		i=$((i + 1)); [ $i -lt 40 ] || { step "NO WINDOW of $1"; return; }; sleep 1
	done
	step "$1 has a window"
}
[ "$1" = 1 ] || { opens Settings glassine-settings glassine-settings; opens KOReader "luajit|koreader" koreader; }
[ "$1" = 1 ] || { sleep "${2:-20}"; ps -eo pid,user,rss,args | grep -v "\[" ; free -m; }
wait
