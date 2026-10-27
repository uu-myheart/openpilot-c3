#!/usr/bin/env bash

#echo on | sudo tee /sys/bus/platform/devices/a600000.ssusb/power/control
#echo host | sudo tee /sys/bus/platform/devices/a600000.ssusb/mode

exec ./launch_chffrplus.sh
