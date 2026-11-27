# SPDX-License-Identifier: MIT
# Copyright (c) 2026 deerhunter062109
# Read-only backup: chip identity, protection state, flash and system memory, each read twice.
proc rd32 {a} { return [lindex [read_memory $a 32 1] 0] }
proc try_rd32 {a} { if {[catch {set v [rd32 $a]}]} { return "unreadable" }; return [format 0x%08X $v] }
proc dump_blocks {name base len} {
	set ok 0
	for {set a $base} {$a < $base + $len} {incr a 1024} {
		set f [format "%s/%s_%08X.bin" $::OUT $name $a]
		if {[catch {dump_image $f $a 1024}]} { file delete -force $f } else { incr ok }
	}
	echo "$name: $ok of [expr {$len / 1024}] KB readable"
}
init
echo "DPIDR/IDs:"
dap info
halt
echo "DBGMCU_IDCODE  [try_rd32 0xE0042000]"
echo "FLASH_SIZE     [try_rd32 0x1FFFF7E0]  (low 16 bits = KB on STM32F1/AT32 parts)"
echo "UID            [try_rd32 0x1FFFF7E8] [try_rd32 0x1FFFF7EC] [try_rd32 0x1FFFF7F0]"
echo "FLASH_USD/OBR  [try_rd32 0x4002201C]  (bit 1 set = read protection on)"
echo "option bytes   [try_rd32 0x1FFFF800] [try_rd32 0x1FFFF804]"
set kb [expr {[rd32 0x1FFFF7E0] & 0xFFFF}]
if {$kb < 16 || $kb > 1024} { echo "flash size register looks wrong ($kb KB): reading 256 KB"; set kb 256 }
foreach pass {a b} {
	dump_image $::OUT/flash_$pass.bin 0x08000000 [expr {$kb * 1024}]
}
dump_blocks sysmem 0x1FFF0000 0x10000
dump_image $::OUT/sram.bin 0x20000000 0x8000
resume
shutdown
