#!/bin/sh
# Prints the addresses tools/build_card.py uses, from pret/pokefirered's
# builds of the Switch ROMs (make firered_switch leafgreen_switch), and checks
# the ROMs against pret's SHA-1s.
#
#   tools/symbols.sh <pokefirered dir>
set -e
cd "$1"
for game in firered leafgreen; do
    echo "== poke${game}_switch.gba"
    sha1sum -c "${game}_switch.sha1"
    arm-none-eabi-nm "poke${game}_switch.elf" | grep -E ' (sGlobalScriptContext|gSaveBlock2Ptr|gSaveBlock1)$'
done
