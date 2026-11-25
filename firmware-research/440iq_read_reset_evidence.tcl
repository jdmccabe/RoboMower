# Fixed MEM-AP reads only. Caller owns the native lease, verifies the exact
# owner Pico/mower and source/tool seal, and explicitly initializes the existing
# 440iq_mem_ap_read.cfg. This file does not initialize, halt or reset a target.
# Debug-port setup may change volatile debug-link state; no target register is
# written, and no reset-history logger or reset-flag clear is called.

proc mower_read_reset_evidence {} {
    set device [lindex [mower.mem read_memory 0xE0042000 32 1] 0]
    if {($device & 0xFFF) != 0x434} { error "STM32F469 identity mismatch" }
    set cpu [lindex [mower.mem read_memory 0xE000ED00 32 1] 0]
    if {(($cpu >> 4) & 0xFFF) != 0xC24} { error "Cortex-M4 identity mismatch" }
    echo [format "RESET_EVIDENCE_DEVICE %08x %08x" $device $cpu]
    set before [lindex [mower.mem read_memory 0x40023874 32 1] 0]
    echo [format "RESET_EVIDENCE_CSR_BEFORE %08x" $before]
    set first [mower.mem read_memory 0x40002850 32 20]
    if {[llength $first] != 20} { error "Incomplete first backup-bank read" }
    set after [lindex [mower.mem read_memory 0x40023874 32 1] 0]
    set second [mower.mem read_memory 0x40002850 32 20]
    if {[llength $second] != 20} { error "Incomplete second backup-bank read" }
    set a {}; set b {}
    foreach word $first { lappend a [format %08x [expr {$word & 0xFFFFFFFF}]] }
    foreach word $second { lappend b [format %08x [expr {$word & 0xFFFFFFFF}]] }
    echo "RESET_EVIDENCE_BKP_FIRST [join $a { }]"
    echo "RESET_EVIDENCE_BKP_SECOND [join $b { }]"
    echo [format "RESET_EVIDENCE_CSR_AFTER %08x" $after]
    if {$a ne $b || ($before & 0xFE000000) != ($after & 0xFE000000)} {
        error "Reset evidence changed; preserve both snapshots, do not retry automatically"
    }
    echo "RESET_EVIDENCE_STABLE_READ_COMPLETE_NO_TARGET_WRITE_HALT_OR_RESET"
}
