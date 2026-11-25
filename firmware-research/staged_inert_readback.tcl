# Read the staged inert package into bootloader SDRAM, never execute/copy it to
# execution SRAM. Both header and complete payload are checked before return.
source [find 440iq_spi_header_capture.tcl]
proc mower_staged_inert_readback {run expected_sum} {
    global fw_original_cr fw_original_freeze fw_original_demcr fw_reset_count fw_may_halt
    if {![file isdirectory $run] || ![file exists [file join $run expected-payload.bin]] ||
        [file exists [file join $run staged-header.bin]] || [file exists [file join $run staged-payload.bin]]} {
        error "New prepared evidence directory required"
    }
    fw_identity
    foreach {address expected} {0x0801CCBC 0xB570 0x0801CE1C 0x4680 0x0801CF76 0x0004} {
        if {[lindex [mower.cpu read_memory $address 16 1] 0] != $expected} {error "Pinned boot instruction differs"}
    }
    set fw_original_cr [fw_word 0xE0042004];set fw_original_freeze [fw_word 0xE0042008];set fw_original_demcr [fw_word 0xE000EDFC]
    echo [format "STAGED_READBACK_ORIGINAL_DEBUG %08X %08X %08X" $fw_original_cr $fw_original_freeze $fw_original_demcr]
    set fw_reset_count 0;set fw_may_halt 0;set breakpoints {}
    set failed [catch {
        fw_temporary_debug;fw_reset_boot init;hc_flag 46774
        cortex_m vector_catch none
        bp 0x0801CCBC 2 hw;lappend breakpoints 0x0801CCBC
        resume;hc_breakpoint_halt 0x0801CCBC
        if {[lindex [mower.cpu read_memory 0x20000000 16 1] 0] != 46774} {error "Normal-app flag changed before selector"}
        rbp 0x0801CCBC;set breakpoints {}
        bp 0x0801CE1C 2 hw;lappend breakpoints 0x0801CE1C
        cortex_m vector_catch reset;hc_flag 0
        resume;set registers [hc_breakpoint_halt 0x0801CE1C]
        if {[dict get $registers r0] != 1} {error "Native header read failed"}
        fw_new_dump [file join $run staged-header.bin] 0x200178AC 24
        set fields [mower.cpu read_memory 0x200178AC 32 6]
        if {[llength $fields] != 6 || [lindex $fields 0] != 1 || [lindex $fields 1] != 135168 ||
            [lindex $fields 2] != $expected_sum || [lindex $fields 3] > 255 || [lindex $fields 4] != 24} {
            error "Staged header is not the exact expected inert package"
        }
        set header_sum 0
        foreach word [lrange $fields 0 4] {foreach shift {0 8 16 24} {incr header_sum [expr {($word >> $shift) & 255}]}}
        if {[lindex $fields 5] != $header_sum} {error "Staged header checksum differs"}
        echo "STAGED_READBACK_HEADER_EXACT_BEFORE_BODY_READ"
        rbp 0x0801CE1C;set breakpoints {}
        # CF76 is immediately after native body verification returns, BEFORE
        # interrupt changes, copy to execution SRAM or a payload branch.
        bp 0x0801CF76 2 hw;lappend breakpoints 0x0801CF76
        resume;set registers [hc_breakpoint_halt 0x0801CF76]
        if {[dict get $registers r0] != 1} {error "Native staged-body checksum/read failed"}
        fw_new_dump [file join $run staged-payload.bin] 0xC0000000 135168
        if {![fw_same [file join $run staged-payload.bin] [file join $run expected-payload.bin] 135168]} {error "Full staged-body readback differs"}
        echo "STAGED_READBACK_FULL_PAYLOAD_EXACT_BEFORE_HANDOFF"
        rbp 0x0801CF76;set breakpoints {};hc_flag 46774
        fw_reset_boot halt;cortex_m vector_catch none;resume
        set started 0
        for {set i 0} {$i < 60} {incr i} {
            mower.cpu arp_poll
            if {([fw_word 0xE000EDF0] & 0x20000) != 0} {error "Application halted on return"}
            if {[fw_word 0xE000ED08] == 0x08020000} {set started 1;break}
            sleep 500
        }
        if {!$started} {error "Application did not return within30 seconds"}
        echo "STAGED_READBACK_NORMAL_APPLICATION_RESUMED"
    } reason]
    foreach address $breakpoints {if {[catch {rbp $address} cleanup]} {set failed 1}}
    if {$failed} {
        catch {halt 500;fw_halted;fw_temporary_debug;hc_flag 46774}
        echo "STAGED_READBACK_STOPPED_KEEP_POWER_AND_PICO_CONNECTED";error $reason
    }
    if {[catch {
        foreach {address value} [list 0xE000EDFC $fw_original_demcr 0xE0042008 $fw_original_freeze 0xE0042004 $fw_original_cr] {
            mower.cpu write_memory $address 32 [list $value]
            if {[fw_word $address] != $value} {error "Staged readback debug cleanup differs"}
        }
    } cleanup]} {
        catch {halt 500;fw_halted;fw_temporary_debug;hc_flag 46774}
        echo "STAGED_READBACK_STOPPED_KEEP_POWER_AND_PICO_CONNECTED";error $cleanup
    }
    echo "STAGED_READBACK_DEBUG_RESTORED_NO_INSTALLER_EXECUTION"
}
