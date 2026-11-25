# Run inside OpenOCD with noinit and all network servers disabled. There is no
# adapter or physical target: this mock rejects every operation except six
# fixed reads. Every failed case leaves its read trace available.
set snapshot_case valid
set snapshot_reads {}
set snapshot_bank_reads 0
set snapshot_csr_reads 0

proc mower.mem {operation address width count} {
    global snapshot_case snapshot_reads snapshot_bank_reads snapshot_csr_reads
    if {$operation ne "read_memory" || $width != 32} { error "Forbidden target operation" }
    lappend snapshot_reads [list $address $width $count]
    if {$address == 0xE0042000 && $count == 1} {
        if {$snapshot_case eq "device"} { return {0x123} }
        return {0x10016434}
    }
    if {$address == 0xE000ED00 && $count == 1} {
        if {$snapshot_case eq "cpu"} { return {0x410FC231} }
        return {0x410FC241}
    }
    if {$address == 0x40023874 && $count == 1} {
        incr snapshot_csr_reads
        if {$snapshot_case eq "csr" && $snapshot_csr_reads == 2} { return {0x18000000} }
        return {0x08000000}
    }
    if {$address == 0x40002850 && $count == 20} {
        incr snapshot_bank_reads
        set words {0x21110901 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0}
        if {$snapshot_case eq "short"} { return [lrange $words 0 18] }
        if {$snapshot_case eq "bank" && $snapshot_bank_reads == 2} { lset words 1 0x41 }
        return $words
    }
    error "Address/count outside fixed reset snapshot"
}

source firmware-research/440iq_read_reset_evidence.tcl
set snapshot_checks 0
foreach scenario {valid device cpu short bank csr} {
    set snapshot_case $scenario
    set snapshot_reads {}; set snapshot_bank_reads 0; set snapshot_csr_reads 0
    set failed [catch {mower_read_reset_evidence} detail]
    if {$scenario eq "valid"} {
        if {$failed || [llength $snapshot_reads] != 6} { error "Valid snapshot failed: $detail" }
    } else {
        if {!$failed} { error "Unsafe/incomplete $scenario snapshot passed" }
        if {$scenario eq "device" && [llength $snapshot_reads] != 1} { error "Read after bad device" }
        if {$scenario eq "cpu" && [llength $snapshot_reads] != 2} { error "Read after bad CPU" }
    }
    incr snapshot_checks
}
echo "RESET_EVIDENCE_OFFLINE_CHECKS_PASSED $snapshot_checks NO_HARDWARE"
shutdown
