# SPDX-License-Identifier: GPL-2.0-or-later
# Sourced by desktop/init for a release: the kernel takes the panel's voltage from this unit's
# own power chip, and the system's own service reads the waveform. Before the display driver
# loads, what the kernel worked out must be the value the owner's backup gave (/etc/panel).
refuse() { say "REFUSED, the panel stays off: $*"; }
value() { $B sed -n "s/^$1 //p" /etc/panel 2>/dev/null; }
number() { case "$1" in ''|*[!0-9]*) return 1 ;; esac; }
panel() {
  [ "$MATCH" = 1 ] || { refuse "not the Vision 3 HD"; return 1; }
  DRIVE=$(value vcom_drive_mv); WAVE=$(value waveform_size)
  number "$DRIVE" && number "$WAVE" || { refuse "no values to compare with"; return 1; }
  $B insmod /lib/modules/tps65185.ko || { refuse "tps65185.ko does not load"; return 1; }
  I2C=; i=0
  while [ $i -lt 10 ]; do
    for d in /sys/bus/i2c/devices/*-0068; do [ -e $d/driver ] && I2C=${d##*/} && break; done
    [ -n "$I2C" ] && break; $B sleep 1; i=$((i+1))
  done
  [ -n "$I2C" ] || { refuse "the kernel took no voltage from the power chip"; return 1; }
  /bin/epd check /dev/i2c-${I2C%-*} $DRIVE || { refuse "the kernel's voltage is not this unit's"; return 1; }
  say "the kernel's voltage is this unit's"
  T=
  for z in /sys/class/thermal/thermal_zone*; do [ "$($B cat $z/type 2>/dev/null)" = epd-thermal ] && T=$($B cat $z/temp 2>/dev/null); done
  [ -n "$T" ] && [ "$T" -ge 10000 ] && [ "$T" -le 40000 ] || { refuse "temperature missing or outside 10..40 C"; return 1; }
  FW=/sys/module/firmware_class/parameters/path
  KEEP=$($B cat $FW)
  # writing nothing would leave the old folder set: name the service's own, as the system sees it
  echo -n /run/glassine/device > $FW
  PATH=/usr/sbin:/usr/bin:/sbin:/bin $B chroot /new /usr/libexec/glassine-panel-waveform || { refuse "the system's waveform service failed"; return 1; }
  F=/new/run/glassine/device/imx/epdc/epdc.fw
  [ "$($B stat -c %s $F 2>/dev/null)" = "$WAVE" ] || { refuse "not this unit's waveform"; return 1; }
  # the kernel looks from the start system's root, not from the system it runs
  echo -n /new/run/glassine/device > $FW
  $B insmod /lib/modules/mxc_epdc_drm.ko || { refuse "mxc_epdc_drm.ko does not load"; return 1; }
  i=0; while [ ! -e /dev/dri/card0 ] && [ $i -lt 10 ]; do $B sleep 1; i=$((i+1)); done
  [ -e /dev/dri/card0 ] || { refuse "no /dev/dri/card0"; return 1; }
  echo -n "$KEEP" > $FW
}
