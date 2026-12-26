#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# What the terminal shows, and the taps it gets (positions as the touch chip reports them).
B=/glassine/busybox
printf '\033[?25l'
echo "^ TOP ^"
echo
echo "Glassine Reader"
echo "sway, from memory"
echo
echo "Linux $($B uname -r | $B cut -d- -f1)"
echo "free memory: $($B awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo) MB"
echo
echo "Please tap, slowly:"
echo "1. top left"
echo "2. top right"
echo "3. bottom right"
echo "4. bottom left"
echo
E=
for d in /sys/class/input/event*; do
	[ -e "$d/device/capabilities/abs" ] && [ "$($B cat "$d/device/capabilities/key")" != 0 ] &&
		$B grep -qiE 'touch|ektf|elan' "$d/device/name" && E=/dev/input/${d##*/}
done
[ -n "$E" ] || { echo "no touch screen found"; echo "no touch device" > /tmp/taps; $B sleep 1000; }
# struct input_event on 32-bit ARM: two 32-bit times, type, code, value
# one event at a time: a pipe from a running hexdump would hold the taps back
exec 3< "$E"
while set -- $($B dd bs=16 count=1 <&3 2>/dev/null | $B od -An -v -tu2); [ $# = 8 ]; do
	type=$5 code=$6 value=$7   # the values here fit 16 bits
	case $type:$code in
	3:53|3:0) x=$value ;;
	3:54|3:1) y=$value ;;
	1:330) down=$value ;;
	0:0) if [ "${down:-0}" = 1 ]; then
			n=$((${n:-0} + 1)); down=2
			echo "tap $n: $x $y" >> /tmp/taps; echo "tap $n: $x $y"
		fi ;;
	esac
done
