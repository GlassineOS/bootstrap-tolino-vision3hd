#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# What the terminal shows. Each tap leaves its number where the compositor sees it; /tmp/taps also
# gets the position the touch driver reports.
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
echo "5. the middle"
echo "The number must appear"
echo "under your finger."
echo
E=
for d in /sys/class/input/event*; do
	[ -e "$d/device/capabilities/abs" ] && [ "$($B cat "$d/device/capabilities/key")" != 0 ] &&
		$B grep -qiE 'touch|ektf|elan' "$d/device/name" && E=/dev/input/${d##*/}
done
[ -n "$E" ] || { echo "no touch screen found"; echo "no touch device" > /tmp/taps; $B sleep 1000; }
# struct input_event on 32-bit ARM: two 32-bit times, type, code, value
(
	n=0
	exec 3< "$E"
	while set -- $($B dd bs=16 count=1 <&3 2>/dev/null | $B od -An -v -tu2); [ $# = 8 ]; do
		type=$5 code=$6 value=$7   # the values here fit 16 bits
		case $type:$code in
		3:53|3:0) x=$value ;;
		3:54|3:1) y=$value ;;
		1:330) down=$value ;;
		0:0) [ "${down:-0}" = 1 ] && { n=$((n + 1)); down=2; echo "driver $n: $x $y" >> /tmp/taps; } ;;
		esac
	done
) &
# the terminal's mouse reports: ESC [ < button ; column ; line M
marks() {
	n=0
	while :; do
		r=$($B dd bs=64 count=1 2>/dev/null); [ -n "$r" ] || return
		case $r in *'[<0;'*M*) ;; *) continue ;; esac
		r=${r#*'[<0;'}; r=${r%%[Mm]*}; n=$((n + 1))
		printf '\033[%s;%sH%s' "${r#*;}" "${r%;*}" "$n"
		echo "sway $n: column ${r%;*} line ${r#*;} of $size" >> /tmp/taps
	done
}
size=$(stty size); stty raw -echo
printf '\033[?1000h\033[?1006h'
marks
